# Demo

`docs/demo.gif` is an illustration of the dashboard, built with [Stageshow](https://github.com/benjitaylor/skills) by Benji Taylor (MIT). To record it again you need Git, Node 20 or later, Chrome and ffmpeg. Start at the root of this repository:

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
(cd /tmp/skills/stageshow && node record.mjs 'http://localhost:5199/?embed=swarm' /tmp/frames)
demo/encode.sh /tmp/frames docs/demo.gif
```

The recorder steps a virtual clock, so every run produces the same frames.
