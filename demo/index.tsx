import type { ReactNode } from 'react'
import { Avatar, Bar, Button, Check, Collapse, Stage, Text, Window, type Act } from '../../kit'
import './swarm.css'

type Lane = 'doing' | 'review' | 'done'
type S = {
  lane: Lane
  lifted: boolean
  asked: boolean
  offered: boolean
  running: boolean
  passed: boolean
  approved: boolean
  cleared: boolean
}

const initial: S = { lane: 'doing', lifted: false, asked: false, offered: false, running: false, passed: false, approved: false, cleared: false }
const poster: S = { lane: 'done', lifted: false, asked: true, offered: true, running: true, passed: true, approved: true, cleared: false }
const REST = { x: 560, y: 556 }

async function carry(a: Act<S>, lane: Lane) {
  await a.set({ lane, lifted: true })
  await a.wait(640)
  await a.set({ lifted: false })
}

async function script(a: Act<S>) {
  await a.wait(800)
  a.mark('ask')
  await a.set({ asked: true })
  await a.wait(420)
  await a.set({ offered: true })
  await a.wait(640)
  await a.move({ at: 'allow', x: 0.84, y: 0.8 })
  await a.wait(280)
  a.mark('allow')
  await a.click()
  await a.set({ running: true })
  await a.wait(260)
  const away = a.move(REST)
  await a.wait(1240)
  a.mark('passed')
  await a.set({ passed: true })
  await away
  await a.wait(420)
  a.mark('review')
  await carry(a, 'review')
  await a.wait(1100)
  a.mark('approve')
  await a.set({ approved: true })
  await a.wait(620)
  await carry(a, 'done')
  await a.wait(2200)
  a.mark('reset')
  await a.set({ cleared: true })
  await a.wait(260)
  await a.snap({ ...initial, cleared: true })
  await a.set({ cleared: false })
  await a.move({ x: REST.x + 1, y: REST.y })
  await a.wait(300)
}

const PEOPLE = { lead: '#3d3a38', parser: '#c2410c', errors: '#4657b8', reviewer: '#0f766e' }
type Who = keyof typeof PEOPLE

const Face = ({ who, size = 28 }: { who: Who; size?: number }) => (
  <Avatar name={who} size={size} style={{ background: PEOPLE[who], color: '#fff' }} />
)

const COLUMN = 237
const FIRST = 36
const PITCH = 120
const LANES: { id: Lane; label: string }[] = [
  { id: 'doing', label: 'In progress' },
  { id: 'review', label: 'In review' },
  { id: 'done', label: 'Done' },
]
const at = (lane: Lane, slot: number) => ({
  transform: `translate(${LANES.findIndex((l) => l.id === lane) * COLUMN}px, ${FIRST + slot * PITCH}px)`,
})

function Issue({ lane, slot, title, bars, id, faces, lifted, waiting, spin }: {
  lane: Lane
  slot: number
  title?: string
  bars?: [number, number]
  id?: number
  faces?: ReactNode
  lifted?: boolean
  waiting?: boolean
  spin?: boolean
}) {
  return (
    <div className="sw-issue" data-lifted={lifted || undefined} data-waiting={waiting || undefined} data-subject={id === 3 || undefined} style={at(lane, slot)}>
      <div className="sw-issue__title">
        {title ?? bars?.map((w) => <Bar key={w} w={w} h={6} tone={2} />)}
      </div>
      <div className="sw-issue__foot">
        <Check on={lane === 'done'} pending={spin} size={16} />
        {id ? <Text className="sw-issue__id">{`#${id}`}</Text> : null}
        <span className="sw-issue__faces">{faces ?? <Avatar plain size={22} />}</span>
      </div>
    </div>
  )
}

function Board({ s }: { s: S }) {
  const review = s.lane === 'review' ? 1 : 0
  const done = s.lane === 'done' ? 1 : 0
  return (
    <div className="sw-board" data-cleared={s.cleared || undefined}>
      {LANES.map((lane, i) => (
        <Text key={lane.id} className="sw-lane" style={{ left: i * COLUMN }}>{lane.label}</Text>
      ))}
      <Issue lane="doing" slot={s.lane === 'doing' ? 1.5 : 0} waiting={s.lane === 'doing'} title="Name the row that failed to parse" id={4} spin faces={<Face who="errors" size={22} />} />
      <Issue lane="review" slot={review} bars={[150, 96]} />
      <Issue lane="review" slot={review + 1} bars={[124, 142]} />
      <Issue lane="review" slot={review + 2} bars={[146, 118]} />
      <Issue lane="done" slot={done} title="Detect tabs and semicolons" id={2} faces={<Face who="parser" size={22} />} />
      <Issue lane="done" slot={done + 1} bars={[136, 84]} />
      <Issue lane="done" slot={done + 2} bars={[158, 110]} />
      <Issue lane="done" slot={done + 3} bars={[120, 90]} />
      <Issue
        lane={s.lane}
        slot={0}
        title="Keep line breaks inside quoted fields"
        id={3}
        lifted={s.lifted}
        spin={s.lane !== 'done'}
        faces={
          <>
            <Face who="parser" size={22} />
            <span className="sw-join" data-on={s.lane !== 'doing' || undefined}><Face who="reviewer" size={22} /></span>
          </>
        }
      />
    </div>
  )
}

function Post({ who, open = true, children }: { who: Who; open?: boolean; children: ReactNode }) {
  return (
    <Collapse open={open} reveal="drop" from="below">
      <div className="sw-post">
        <Face who={who} />
        <div className="sw-post__main">
          <Text className="sw-post__who">{who}</Text>
          {children}
        </div>
      </div>
    </Collapse>
  )
}

const Say = ({ children }: { children: string }) => <Text className="sw-say">{children}</Text>

function Chat({ s }: { s: S }) {
  return (
    <div className="sw-chat" data-cleared={s.cleared || undefined}>
      <div className="sw-feed" data-crop>
        <Post who="reviewer"><Say>Read the patch. #2 is approved.</Say></Post>
        <Post who="lead"><Say>parser takes #3, errors takes #4.</Say></Post>
        <Post who="errors"><Say>Does #2 strip the byte order mark?</Say></Post>
        <Post who="parser"><Say>Yes, before the first field.</Say></Post>
        <Post who="parser" open={s.asked}>
          <Say>#3 is written. Can I run the tests?</Say>
          <Collapse open={s.offered} reveal="drop" from="below">
            <div className="sw-run">
              <code>pytest test_csv.py</code>
              <span className="sw-run__end">
                <span className="sw-run__ask" data-off={s.running || undefined}>
                  <Button>Deny</Button>
                  <Button variant="primary" data-target="allow">Allow</Button>
                </span>
                <span className="sw-run__state" data-on={s.running || undefined}>
                  <span className="sw-run__count" data-on={s.passed || undefined}>12 passed</span>
                  <Check on={s.passed} pending={s.running} size={16} />
                </span>
              </span>
            </div>
          </Collapse>
        </Post>
        <Post who="reviewer" open={s.approved}><Say>Line breaks hold. #3 is approved.</Say></Post>
      </div>
    </div>
  )
}

export default function SwarmDemo() {
  const look = new URLSearchParams(location.search).get('look') ?? 'light'
  return (
    <Stage
      width={960}
      height={600}
      initial={initial}
      poster={poster}
      script={script}
      play="once"
      fidelity="standard"
      theme={look === 'dark' ? 'dark' : 'light'}
      cursor={{ at: REST, style: 'large', idle: 1600 }}
      className={`sw sw-${look}`}
      accent="#c2410c"
    >
      {(s) => (
        <>
          <Window title="Swarm" className="sw-window" body={{ className: 'sw-body' }}>
            <div className="sw-head">
              <Text className="sw-head__title">CSV importer</Text>
            </div>
            <Board s={s} />
          </Window>
          <Chat s={s} />
        </>
      )}
    </Stage>
  )
}
