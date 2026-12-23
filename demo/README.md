# Demo

`docs/demo.gif` and `docs/demo-dark.gif` illustrate the issue board, chat and command requests. They are drawn for the README and are not a recording of the dashboard. They are built with [Stageshow](https://github.com/benjitaylor/skills) by Benji Taylor (MIT). To record it again you need Git, Node 20 or later, Chrome and ffmpeg. Start at the root of this repository:

```sh
git clone https://github.com/benjitaylor/skills /tmp/skills
git -C /tmp/skills checkout 299140fafd08df55a9c234e610c3f64af3f45531
mkdir /tmp/skills/stageshow/examples/swarm
cp demo/index.tsx demo/swarm.css /tmp/skills/stageshow/examples/swarm/
cp demo/record.mjs /tmp/skills/stageshow/
cd /tmp/skills/stageshow
npm ci
npx vite playground --config playground/vite.config.ts --port 5199
```

Leave that running. In a second terminal, also at the root of this repository:

```sh
(cd /tmp/skills/stageshow && node record.mjs 'http://localhost:5199/?embed=swarm&look=light' /tmp/light)
(cd /tmp/skills/stageshow && node record.mjs 'http://localhost:5199/?embed=swarm&look=dark' /tmp/dark)
demo/encode.sh /tmp/light docs/demo.gif
demo/encode.sh /tmp/dark docs/demo-dark.gif
```

The recorder steps a virtual clock, so every run produces the same frames. It splits the work across four Chrome windows.
