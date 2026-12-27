import { useRef, useState } from 'react'
import { type BackupCounts, type BackupData, useChange, useGet } from '../api'
import { day, moment } from '../format'
import { Card, Icon, Loading, Problem } from '../parts/ui'

const WORDS: [keyof BackupCounts, string, string][] = [['shares', 'share', 'shares'], ['sales', 'sale', 'sales'], ['dividends', 'dividend', 'dividends'], ['watched', 'watched stock', 'watched stocks'], ['alerts', 'alert', 'alerts'], ['screens', 'saved screen', 'saved screens']]
/** "5 shares, 3 sales and 1 alert" */
export const contents = (c: BackupCounts) => {
  const parts = WORDS.filter(([k]) => c[k]).map(([k, one, many]) => `${c[k]} ${c[k] === 1 ? one : many}`)
  return parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : parts[0] ?? 'only your settings'
}

interface Chosen { title: string; made_at: string; counts: BackupCounts; name?: string; file?: File }
type Picker = (o: { suggestedName: string; types: { description: string; accept: Record<string, string[]> }[] }) => Promise<{ createWritable: () => Promise<{ write: (b: Blob) => Promise<void>; close: () => Promise<void> }> }>

async function send(path: string, file?: File) {
  const r = await fetch('/api' + path, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file }), d = await r.json()
  if (!r.ok) throw new Error(d.detail ?? 'That did not work.')
  return d
}

/** Saves a copy where the user chooses. Browsers without a "Save as" window put it in the Downloads folder. */
async function saveCopy(): Promise<string> {
  const name = `stock-analyser-${new Date().toLocaleDateString('en-CA')}.json`, pick = (window as unknown as { showSaveFilePicker?: Picker }).showSaveFilePicker
  let target = null
  if (pick) {
    try { target = await pick.call(window, { suggestedName: name, types: [{ description: 'Stock Analyser backup', accept: { 'application/json': ['.json'] } }] }) } catch (e) { if ((e as Error).name === 'AbortError') return ''; /* not allowed here: use Downloads */ }
  }
  const r = await fetch('/api/backup/file')
  if (!r.ok) throw new Error((await r.json()).detail)
  const blob = await r.blob()
  if (target) { const w = await target.createWritable(); await w.write(blob); await w.close(); return 'Saved.' }
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  return `Saved in your Downloads folder as ${name}.`
}

export function Backup() {
  const { data: d, error, refetch } = useGet<BackupData>('/backup', 60000), [chosen, setChosen] = useState<Chosen | null>(null), [problem, setProblem] = useState(''), [done, setDone] = useState('')
  const input = useRef<HTMLInputElement>(null), copy = useChange(saveCopy)
  const back = useChange((c: Chosen) => send('/backup/restore' + (c.name ? '?name=' + encodeURIComponent(c.name) : ''), c.file))
  if (error) return <Problem error={error} retry={refetch} />
  if (!d) return <Loading />
  const start = (c: Chosen) => { setChosen(c); setProblem(''); setDone(''); back.reset() }
  const read = async (file?: File) => { if (!file) return; setProblem(''); setDone(''); setChosen(null); try { start({ title: file.name, file, ...(await send('/backup/read', file)) }) } catch (e) { setProblem((e as Error).message) } }
  const newest = d.files.find((f) => !f.before_restore)
  return <>
    {d.error && <p className="card warn error" role="alert">{d.error}</p>}
    <div className="grid c2">
      <Card title="Your own data"><p>{d.something ? <>You have <b className="b">{contents(d.now)}</b>.</> : 'You have not added anything of your own yet.'}</p>
        <p className="lab" style={{ marginTop: 10 }}>{newest ? <>Last automatic copy: <b className="b">{moment(newest.made_at)}</b>. </> : 'The first automatic copy is made a few minutes after you add something. '}The app makes one by itself on each day that something changed, and keeps the last 30.</p>
        <p className="lab" style={{ marginTop: 10 }}>They are in <span className="path">{d.folder}</span>, on this computer only.</p></Card>
      <Card title="Keep a copy somewhere else"><p>If this computer is lost or breaks, the automatic copies go with it. Save one on a USB drive now and then.</p>
        <div className="row wrap" style={{ marginTop: 16 }}><button className="btn" disabled={!d.something || copy.isPending} onClick={() => copy.mutate()}><Icon name="data" size={17} />Save a copy</button>{copy.data && <span className="lab" role="status">{copy.data}</span>}</div>
        {copy.error && <p className="error" role="alert" style={{ marginTop: 10 }}>{copy.error.message}</p>}
        <p className="lab" style={{ marginTop: 14 }}>The file has no password. Anyone who opens it can see your shares, so keep it safe.</p></Card>
    </div>
    <Card title="Bring your data back" right={<><input ref={input} type="file" accept=".json" hidden aria-label="Backup file" onChange={(e) => { read(e.target.files?.[0]); e.target.value = '' }} /><button className="btn line" onClick={() => input.current?.click()}><Icon name="up" size={16} />Use a file</button></>}>
      {problem && <p className="error" role="alert" style={{ marginBottom: 12 }}>{problem}</p>}
      {done && <p className="up b" role="status" style={{ marginBottom: 12 }}>{done}</p>}
      {chosen && <div className="card warn" style={{ marginBottom: 16 }}><p><b className="b">Bring back {contents(chosen.counts)}?</b> The copy is from {moment(chosen.made_at)}{chosen.file && `, in the file ${chosen.title}`}.</p>
        <p className="lab" style={{ marginTop: 8 }}>{d.something ? `It replaces what you have now (${contents(d.now)}). That is saved first, so you can go back.` : 'Prices and scores are not touched.'}</p>
        {back.error && <p className="error" role="alert" style={{ marginTop: 8 }}>{back.error.message}</p>}
        <div className="row" style={{ marginTop: 14 }}><button className="btn" disabled={back.isPending} onClick={() => back.mutate(chosen, { onSuccess: () => { setDone(`Done. You have ${contents(chosen.counts)} again.`); setChosen(null) } })}>{back.isPending ? 'Working…' : 'Yes, bring it back'}</button><button className="btn line" onClick={() => setChosen(null)}>Cancel</button></div></div>}
      {!d.files.length ? <p className="lab">No copies in the folder yet. If you have one on a USB drive, press Use a file.</p> : <div className="scroll" style={{ maxHeight: 420, overflowY: 'auto' }}><table>
        <thead><tr><th>Copy from</th><th className="left">What is in it</th><th /></tr></thead>
        <tbody>{d.files.map((f) => <tr key={f.name}><td><span className="b">{moment(f.made_at)}</span>{f.before_restore && <div className="lab">saved before you brought back an older copy</div>}</td><td className="left" style={{ whiteSpace: 'normal' }}>{contents(f.counts)}</td><td><button className="link" aria-label={`Bring back the copy from ${moment(f.made_at)}`} onClick={() => start({ title: f.name, ...f })}>Bring back</button></td></tr>)}</tbody></table></div>}
      <p className="lab" style={{ marginTop: 14 }}>Not in a copy: prices and company results (the app downloads them again), your keys in the .env file, and past backtests.{d.restored && ` Last brought back on ${moment(d.restored.at)}, from the copy of ${day(d.restored.from)}.`}</p>
    </Card>
  </>
}
