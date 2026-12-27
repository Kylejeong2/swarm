import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from tests.support import SCRIPTS, SwarmTest

BROWSER = """
const assert=require('node:assert/strict')
class Element{
  constructor(){Object.assign(this,{value:'',textContent:'',dataset:{},children:[],kids:[],html:''})}
  get innerHTML(){return this.html}
  set innerHTML(html){
    if(this.kids.includes(document.activeElement))document.activeElement=null
    this.html=html
    this.kids=[...html.matchAll(/<(?:button|g)\\b([^>]*)>/g)].map(m=>{
      const kid=new Element()
      for(const [,k,v] of m[1].matchAll(/data-([a-z]+)="([^"]*)"/g))kid.dataset[k]=v
      return kid
    })
  }
  contains(node){return node===this||this.kids.includes(node)}
  querySelectorAll(){return this.kids}
  focus(){document.activeElement=this}
  setAttribute(){}
}
const elements={}
globalThis.document={
  activeElement:null,
  getElementById:id=>elements[id]??=new Element(),
  addEventListener(){}
}
globalThis.location={hash:'#key'}
globalThis.setInterval=()=>{}
let clock=1800000000000
Date.now=()=>clock
const server={
  ok:true,
  control:async()=>({ok:true,json:async()=>''}),
  state:{title:'Test',workers:{},board:[],events:[],limit:1,wakes:1,helpers:0,daemon:null,
    issues:[{title:'First',status:'open',owner:null,reviewer:null,revision:0,updated:clock/1000}]}
}
globalThis.fetch=async path=>path==='/control'?server.control():{ok:server.ok,text:async()=>JSON.stringify(server.state)}
"""


class DashboardTest(SwarmTest):
    def setUp(self):
        super().setUp()
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))

    def test_dashboard_orphans(self):
        from dashboard import snapshot

        self.team("add", "worker", "inspect", "--provider", "/bin/cat")
        path = self.run_dir / "state.json"
        data = json.loads(path.read_text())
        data["daemon"] = os.getpid()
        data["workers"]["worker"]["status"] = "running"
        path.write_text(json.dumps(data))
        view = snapshot(self.run_dir)
        self.assertIsNone(view["daemon"])
        self.assertEqual(view["workers"]["worker"]["status"], "orphaned")

    def control(self, parts, key=None):
        import dashboard

        servers = []

        class Server(dashboard.LocalServer):
            def __init__(self, *args):
                super().__init__(*args)
                servers.append(self)

        out = io.StringIO()
        with (
            patch.object(dashboard, "LocalServer", Server),
            patch("socket.getfqdn", side_effect=AssertionError("DNS lookup")),
            contextlib.redirect_stdout(out),
        ):
            thread = threading.Thread(
                target=dashboard.serve, args=(self.run_dir,), daemon=True
            )
            thread.start()
            end = time.monotonic() + 5
            while "\n" not in out.getvalue() and time.monotonic() < end:
                time.sleep(0.01)
        address, secret = re.fullmatch(r"http://(.+)/#(.+)\n", out.getvalue()).groups()
        client = HTTPConnection(address, timeout=5)
        try:
            client.request(
                "POST",
                "/control",
                json.dumps(parts) if parts else None,
                {"Authorization": f"Bearer {key or secret}"},
            )
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()
            servers[0].shutdown()
            thread.join(5)

    def test_busy_run_is_not_an_invalid_request(self):
        with patch(
            "dashboard.subprocess.run",
            side_effect=subprocess.TimeoutExpired("swarm", 15),
        ):
            status, message = self.control(["pause", "worker"])
        self.assertEqual(status, 400)
        self.assertIn("busy", message)

    def test_wrong_key_gets_a_readable_error(self):
        status, message = self.control(None, key="wrong")
        self.assertEqual(status, 403)
        self.assertEqual(message, "Check the dashboard link")

    def test_long_goal_leaves_room_for_the_board(self):
        page = (SCRIPTS / "dashboard.html").read_text(encoding="utf-8")
        rule = re.search(r"^h1\{(.*)\}$", page, re.MULTILINE)[1]
        self.assertIn("max-height", rule)
        self.assertIn("overflow:auto", rule)

    def browser(self, scenario):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        page = (SCRIPTS / "dashboard.html").read_text(encoding="utf-8")
        script = page.split("<script>")[1].split("</script>")[0]
        r = subprocess.run(
            [node, "-"],
            input=f"{BROWSER}{script}\n;(async()=>{{\nawait refresh()\n{scenario}\n}})()",
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_request_filter_and_reply(self):
        self.browser("""
server.state.board=[['','a','@lead [ask m1] Check @b',{kind:'ask',id:'m1',to:'lead'}],['','b','@lead other']]
server.state.pending={m1:{acknowledged:true}}
await refresh()
get('pending').onclick()
assert.match(get('feed').innerHTML,/Acknowledged/)
assert.doesNotMatch(get('feed').innerHTML,/other/)
get('recipient').value='b'
assert.equal(filtered().length,0)
let sent
globalThis.fetch=async(path,options)=>{
  if(path==='/control')sent=JSON.parse(options.body)
  return {ok:true,json:async()=>'',text:async()=>JSON.stringify(server.state)}
}
get('mode').value='reply'
get('message').value='m1 Both fixtures pass'
await get('compose').onsubmit({preventDefault(){}})
assert.deepEqual(sent,['reply','m1','Both fixtures pass'])
""")

    def test_refresh_keeps_keyboard_focus(self):
        self.browser("""
get('issues').kids[0].focus()
server.state.issues.unshift({...server.state.issues[0],title:'Earlier'})
server.state.issues[1].title='Changed'
await refresh()
assert.match(get('issues').innerHTML,/Changed/)
assert.equal(document.activeElement?.dataset.issue,'1')
""")

    def test_refresh_keeps_the_graph_position(self):
        self.browser("""
view='Team'
draw()
get('graph').scrollLeft=300
const replace=Object.getOwnPropertyDescriptor(Element.prototype,'innerHTML').set
Object.defineProperty(get('content'),'innerHTML',{set(html){
  replace.call(this,html)
  elements.graph=new Element()
}})
server.state.workers.worker={status:'running',parent:'lead',slots:1,attempt:1}
await refresh()
assert.match(get('content').html,/worker/)
assert.equal(get('graph').scrollLeft,300)
""")

    def test_sending_keeps_the_next_message(self):
        self.browser("""
let answer
server.control=()=>new Promise(resolve=>{answer=resolve})
get('message').value='@lead first'
let sent=get('compose').onsubmit({preventDefault(){}})
assert.equal(get('message').value,'')
get('message').value='@lead second'
answer({ok:true,json:async()=>''})
await sent
assert.equal(get('message').value,'@lead second')
sent=get('compose').onsubmit({preventDefault(){}})
answer({ok:false,json:async()=>'Unknown recipient'})
await sent
assert.equal(get('message').value,'@lead second')
assert.equal(get('error').textContent,'Unknown recipient')
sent=get('compose').onsubmit({preventDefault(){}})
get('message').value='@lead third'
answer({ok:false,json:async()=>'Unknown recipient'})
await sent
assert.equal(get('message').value,'@lead second @lead third')
""")

    def test_issue_ages_advance_while_the_run_is_idle(self):
        self.browser("""
assert.match(get('issues').innerHTML,/just now/)
clock+=600000
await refresh()
assert.match(get('issues').innerHTML,/10m ago/)
""")

    def test_incomplete_link_is_explained(self):
        self.browser("""
server.ok=false
await refresh()
assert.equal(get('live').textContent,'Check the dashboard link')
""")


if __name__ == "__main__":
    unittest.main()
