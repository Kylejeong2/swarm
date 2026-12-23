import type { ReactNode } from 'react'
import { Bar, Button, Collapse, Stage, Text, Window, type Act, type Layout } from '../../kit'
import './swarm.css'

type Status = 'review' | 'doing' | 'open' | 'done'
type S = {
  picked: boolean
  asked: boolean
  allowed: boolean
  passed: boolean
  ready: boolean
  approved: boolean
}

const initial: S = {
  picked: false,
  asked: false,
  allowed: false,
  passed: false,
  ready: false,
  approved: false,
}
const poster: S = {
  picked: true,
  asked: true,
  allowed: true,
  passed: true,
  ready: true,
  approved: true,
}
const REST = { x: 560, y: 101 }

async function script(a: Act<S>) {
  await a.wait(1100)

  a.mark('pick')
  await a.set({ picked: true })
  await a.wait(1500)

  a.mark('ask')
  await a.set({ asked: true })
  await a.wait(1100)
  await a.move({ at: 'allow', x: 0.62, y: 0.62 })
  await a.wait(350)

  a.mark('allow')
  await a.click()
  await a.set({ allowed: true })
  const away = a.move(REST)
  await a.wait(320)
  await a.set({ passed: true })
  await away
  await a.wait(1300)

  a.mark('review')
  await a.set({ ready: true })
  await a.wait(1900)

  a.mark('approve')
  await a.set({ approved: true })
  await a.wait(2600)
  a.mark('done')
}

const LABELS: Record<Status, string> = {
  review: 'In review',
  doing: 'In progress',
  open: 'Unassigned',
  done: 'Done',
}
const ORDER: Status[] = ['review', 'doing', 'open', 'done']

type Issue = { id: number; title: string; status: Status; owner: string }

function issues(s: S): Issue[] {
  const parser: Status = s.approved ? 'done' : s.ready ? 'review' : 'doing'
  return [
    { id: 3, title: 'Quoted fields keep newlines', status: parser, owner: 'parser' },
    { id: 4, title: 'Report the malformed row', status: s.picked ? 'doing' : 'open', owner: s.picked ? 'errors' : '' },
    { id: 5, title: 'Stream files over 1 GB', status: 'open', owner: '' },
    { id: 2, title: 'Detect the delimiter', status: 'done', owner: 'errors' },
    { id: 1, title: 'Read a header row', status: 'done', owner: 'parser' },
  ]
}

const HEAD = 34
const ITEM = 45
const GAP = 14

function place(all: Issue[]) {
  const rows = new Map<number, number>()
  const heads = new Map<Status, { y: number; count: number }>()
  let y = 0
  for (const status of ORDER) {
    const group = all.filter((i) => i.status === status)
    heads.set(status, { y, count: group.length })
    if (!group.length) continue
    y += HEAD
    for (const issue of group) {
      rows.set(issue.id, y)
      y += ITEM
    }
    y += GAP
  }
  return { rows, heads }
}

const HUES: Record<string, number> = { lead: 200, parser: 18, errors: 262, reviewer: 150 }

function Face({ who }: { who: string }) {
  const hue = HUES[who]
  return (
    <span className="sw-face" style={{ background: `hsl(${hue} 60% 90%)`, color: `hsl(${hue} 55% 28%)` }}>
      {who.slice(0, 2)}
    </span>
  )
}

function Post({ who, time, show = true, children }: { who: string; time: string; show?: boolean; children: ReactNode }) {
  return (
    <Collapse open={show} reveal="drop" from="below">
      <div className="sw-post">
        <Face who={who} />
        <div>
          <div className="sw-post__by">
            <Text className="sw-post__who">{who}</Text>
            <Text className="sw-post__time" tone={2}>{time}</Text>
          </div>
          <div className="sw-post__body">{children}</div>
        </div>
      </div>
    </Collapse>
  )
}

const Ref = ({ n }: { n: number }) => <span className="sw-ref">#{n}</span>
const At = ({ n }: { n: string }) => <span className="sw-at">@{n}</span>

function Chat({ s }: { s: S }) {
  return (
    <div className="sw-chat">
      <div className="sw-feed">
        <Post who="reviewer" time="13:52"><Ref n={1} /> approved. Header names keep their case</Post>
        <Post who="errors" time="13:55"><At n="parser" /> does #1 trim a BOM? #2 depends on it</Post>
        <Post who="parser" time="13:56"><At n="errors" /> yes, before the first field</Post>
        <Post who="reviewer" time="14:01"><Ref n={2} /> approved. Tabs and semicolons both work</Post>
        <Post who="lead" time="14:02"><At n="parser" /> <Ref n={3} /> is yours: Quoted fields keep newlines</Post>
        <Post who="errors" time="14:03" show={s.picked}><Ref n={4} /> picked up: Report the malformed row</Post>
        <Post who="parser" time="14:04" show={s.asked}><At n="lead" /> c7 asks to run: pytest tests/test_csv.py</Post>
        <Post who="parser" time="14:05" show={s.ready}><At n="reviewer" /> <Ref n={3} /> is ready for review. 12 tests pass</Post>
        <Post who="reviewer" time="14:06" show={s.approved}><Ref n={3} /> approved. CRLF and escaped quotes hold</Post>
      </div>
      <div className="sw-compose">
        <span className="sw-compose__field"><Bar w={148} h={6} tone={2} /></span>
        <Button variant="primary" size="large">Post</Button>
      </div>
    </div>
  )
}

function Board({ s }: { s: S }) {
  const all = issues(s)
  const { rows, heads } = place(all)
  return (
    <div className="sw-board" data-crop>
      <div className="sw-board__list">
        {ORDER.map((status) => {
          const head = heads.get(status)!
          return (
            <div key={status} className="sw-head" data-empty={!head.count || undefined} style={{ transform: `translateY(${head.y}px)` }}>
              <Text className="sw-head__label">{LABELS[status]}</Text>
              <Text className="sw-quiet">{String(head.count || 1)}</Text>
            </div>
          )
        })}
        {all.map((issue) => (
          <div key={issue.id} className="sw-issue" data-lit={(issue.id === 3 && issue.status !== 'doing') || undefined} style={{ transform: `translateY(${rows.get(issue.id)}px)` }}>
            <span className="sw-mark" data-status={issue.status}>
              <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden>
                <circle cx="7" cy="7" r="5.6" />
                <path d="M4.4 7.2 6.2 9l3.4-3.7" />
              </svg>
            </span>
            <Text className="sw-issue__id" tone={2}>{`#${issue.id}`}</Text>
            <Text className="sw-issue__title">{issue.title}</Text>
            <Text className="sw-issue__owner" tone={2}>{issue.owner}</Text>
          </div>
        ))}
      </div>
    </div>
  )
}

function Scene({ s }: { s: S; layout: Layout }) {
  return (
    <Window title="Swarm" className="sw-window" body={{ className: 'sw-body' }}>
      <div className="sw-top">
        <Text className="sw-top__title">Verify CSV import</Text>
        <Text className="sw-quiet">4 agents working</Text>
      </div>
      <Collapse open={s.asked && !s.passed} reveal="drop">
        <div className="sw-ask__room">
        <div className="sw-ask">
          <div>
            <Text className="sw-ask__who">parser asks to run a command</Text>
            <code className="sw-ask__code">pytest tests/test_csv.py</code>
          </div>
          <div className="sw-ask__do">
            <Button size="large">Deny</Button>
            <span data-target="allow" data-cursor="pointer">
              <Button variant="primary" size="large">Allow once</Button>
            </span>
          </div>
        </div>
        </div>
      </Collapse>
      <div className="sw-main">
        <Chat s={s} />
        <Board s={s} />
      </div>
    </Window>
  )
}

export default function SwarmDemo() {
  return (
    <Stage
      width={960}
      height={540}
      initial={initial}
      poster={poster}
      script={script}
      play="once"
      fidelity="realistic"
      cursor={{ at: REST, style: 'large' }}
      className="sw-stage"
      accent="#b93a0b"
    >
      {(s, _rect, layout) => <Scene s={s} layout={layout} />}
    </Stage>
  )
}
