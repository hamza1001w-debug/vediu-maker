'use client';

import { useEffect, useState, type FormEvent } from 'react';

type Models = {
  ready: boolean;
  builtin?: boolean;
  script_ready?: boolean;
  motion_ready?: boolean;
  voice_languages?: string[];
  url?: string;
  message: string;
  setup?: { status: string; message?: string };
};
type Job = {
  id: string;
  title: string;
  kind?: string;
  status: string;
  progress?: string;
  error?: string;
  nodes?: Record<string, { status: string }>;
  exports?: { file: string }[];
  local_result?: { script?: unknown };
  video_url?: string;
};
const pages = ['Create video', 'Live workflow', 'Video library', 'Local models'] as const;
type Screen = typeof pages[number];
const stages = {
  idea: 'Idea', planning: 'Production plan', script: 'Script', script_review: 'Script review',
  character: 'Character', voice: 'Voiceover', visuals: 'Scene generation', render: 'MP4 assembly',
  backend: 'Local model server', captions: 'Subtitles', qa: 'Quality check',
  review: 'Final review', publish: 'Publishing'
};
const stateLabels: Record<string, string> = {
  complete: 'Completed', ready: 'Ready', running: 'Running now', generating: 'In progress',
  waiting: 'Waiting', not_recorded: 'Unrecorded', interrupted: 'Interrupted',
  awaiting_approval: 'Awaiting approval'
};
const label = (status: string) => stateLabels[status] || status.replaceAll('_', ' ');
const active = (job: Job) => ['generating', 'rendering', 'writing', 'queued'].includes(job.status);
const videoUrl = (job: Job) => {
  const filename = job.exports?.filter(item => item.file.endsWith('.mp4')).at(-1)?.file;
  return job.video_url || (filename ? `/api/local/files/${job.id}/${filename}` : undefined);
};

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch('/api/local/' + path, {
    cache: 'no-store',
    ...(body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  });
  const result = await response.json();
  if (!response.ok) throw Error(typeof result.message === 'string' ? result.message : 'Local service request failed.');
  return result;
}

export default function Page() {
  const [screen, setScreen] = useState<Screen>('Create video');
  const [mode, setMode] = useState<'video' | 'script'>('video');
  const [jobs, setJobs] = useState<Job[]>([]);
  const [models, setModels] = useState<Models>();
  const [selected, setSelected] = useState('');
  const [title, setTitle] = useState('');
  const [brief, setBrief] = useState('');
  const [script, setScript] = useState('');
  const [language, setLanguage] = useState('en');
  const [duration, setDuration] = useState(15);
  const [voice, setVoice] = useState(false);
  const [subtitles, setSubtitles] = useState(false);
  const [address, setAddress] = useState('');
  const [error, setError] = useState('');
  const [pollError, setPollError] = useState('');
  const [busy, setBusy] = useState(false);

  const running = jobs.find(active);
  const focused = jobs.find(job => job.id === selected) || running || jobs[0];
  const videoReady = models?.builtin ? models.motion_ready : models?.ready;
  const voiceAvailable = !models?.builtin || models.voice_languages?.includes(language);
  const allowedDuration = models?.builtin && mode === 'video' ? 15 : duration;

  useEffect(() => {
    let stopped = false;
    let pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const result = await request<Job[]>('jobs');
        if (!stopped) {
          setJobs(result);
          setPollError('');
        }
      } catch {
        if (!stopped) setPollError('The local engine is disconnected. Reconnecting automatically.');
      } finally {
        pending = false;
      }
    }
    void refresh();
    const timer = setInterval(refresh, 2000);
    return () => { stopped = true; clearInterval(timer); };
  }, []);

  async function checkModels() {
    const state = await request<Models>('models');
    setModels(state);
    setAddress(state.url || '');
  }

  useEffect(() => {
    void checkModels().catch(() => {});
  }, [pollError]);

  useEffect(() => {
    if (models?.setup?.status !== 'installing') return;
    const timer = setInterval(() => void request<Models>('models').then(setModels).catch(() => {}), 3000);
    return () => clearInterval(timer);
  }, [models?.setup?.status]);

  function navigate(next: Screen) {
    setScreen(next);
    setError('');
    if (next === 'Live workflow') setSelected(running?.id || '');
  }

  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    try { await action(); }
    catch (problem) { setError(problem instanceof Error ? problem.message : 'Local request failed.'); }
    finally { setBusy(false); }
  }

  function start(event: FormEvent) {
    event.preventDefault();
    void perform(async () => {
      const job = await request<Job>('jobs', {
        kind: mode, title, brief, script, duration: allowedDuration, language,
        voice: voice && !!voiceAvailable, subtitles
      });
      setJobs(current => [job, ...current.filter(item => item.id !== job.id)]);
      setSelected(job.id);
      setScreen('Live workflow');
    });
  }

  function useScript(job: Job) {
    if (typeof job.local_result?.script !== 'string') return;
    setScript(job.local_result.script);
    setTitle(job.title);
    setMode('video');
    navigate('Create video');
  }

  function details(job: Job) {
    const url = videoUrl(job);
    const text = job.local_result?.script;
    return <>
      {job.error && <p className="alert" role="alert">{job.error}</p>}
      {url && <div className="output"><video controls preload="metadata" src={url} /><a className="primary" href={url} download>Download MP4</a></div>}
      {typeof text === 'string' && <details open={job.kind === 'script'}>
        <summary>Script</summary>
        <pre dir="auto">{text}</pre>
        <button type="button" className="secondary" onClick={() => useScript(job)}>Use this script</button>
      </details>}
    </>;
  }

  return <div className="shell">
    <header className="topbar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">▶</span><div>roshniflow<small>Local video studio</small></div></div>
      <span className="connection"><i className={pollError ? 'offline' : ''} />{pollError ? 'Engine offline' : !models ? 'Connecting' : 'Local engine online'}</span>
    </header>
    <nav className="navigation" aria-label="Workspace">
      {pages.map(page => <button key={page} aria-current={page === screen ? 'page' : undefined} onClick={() => navigate(page)}>{page}</button>)}
    </nav>
    <main>
      {pollError && <p className="alert" role="status">{pollError}</p>}
      {error && <p className="alert" role="alert">{error}</p>}
      {screen === 'Create video' && <>
        <h1>Create a video</h1>
        <p className="intro">Paste a script, or write one locally from an idea.</p>
        <form className="panel" onSubmit={start}>
          <div className="choice" aria-label="Script source">
            <button type="button" aria-pressed={mode === 'video'} onClick={() => setMode('video')}>Paste a script</button>
            <button type="button" aria-pressed={mode === 'script'} onClick={() => setMode('script')}>Write a script locally</button>
          </div>
          <label><span>Title <span className="muted">(optional)</span></span><input value={title} onChange={event => setTitle(event.target.value)} maxLength={120} /></label>
          {mode === 'video' ? <label>Your script<textarea required minLength={3} maxLength={12000} value={script}
            onChange={event => setScript(event.target.value)} dir="auto"
            placeholder={'Scene 1\nVisuals: A hiker unfolds a map on a forest trail.\nNarration: Every step is a journey.'} />
            {models?.builtin && <small>Use up to three scenes. Add Narration lines for voiceover or subtitles.</small>}
          </label> : <label>Video idea<textarea required minLength={3} maxLength={12000} value={brief}
            onChange={event => setBrief(event.target.value)} dir="auto" placeholder="A short story about taking the first step on a forest trail." /></label>}
          <div className="fields">
            <label>Language<select value={language} onChange={event => setLanguage(event.target.value)}>
              <option value="en">English</option><option value="ur">Urdu</option>
            </select></label>
            <label>Duration<select value={allowedDuration} onChange={event => setDuration(Number(event.target.value))}>
              {(models?.builtin && mode === 'video' ? [15] : [15, 30, 45, 60]).map(seconds => <option key={seconds} value={seconds}>{seconds} seconds</option>)}
            </select></label>
          </div>
          {mode === 'video' && <div className="switches">
            <label><input type="checkbox" checked={voice && !!voiceAvailable} disabled={!voiceAvailable} onChange={event => setVoice(event.target.checked)} /> Voiceover</label>
            <label><input type="checkbox" checked={subtitles} onChange={event => setSubtitles(event.target.checked)} /> Subtitles</label>
            {!voiceAvailable && <small>Offline voice is unavailable for this language.</small>}
          </div>}
          <div className="actions">
            <button className="primary" disabled={busy || !!running || !!pollError || !(mode === 'video' ? videoReady : models?.script_ready)}>
              {busy ? 'Starting…' : mode === 'video' ? 'Generate video locally' : 'Write script locally'}
            </button>
            {running ? <button type="button" className="secondary" onClick={() => navigate('Live workflow')}>View running job</button>
              : models && !(mode === 'video' ? videoReady : models.script_ready) && <button type="button" className="secondary" onClick={() => navigate('Local models')}>Check local models</button>}
          </div>
          {mode === 'video' && models?.builtin && <small>Built-in CPU video is a 15-second draft. Scene generation can take several minutes.</small>}
        </form>
      </>}
      {screen === 'Live workflow' && <>
        <h1>Live workflow</h1>
        <p className="intro">Follow the active node and open the result when it’s ready.</p>
        {focused ? <section className="panel">
          <label>Production<select value={focused.id} onChange={event => setSelected(event.target.value)}>
            {jobs.map(job => <option key={job.id} value={job.id}>{job.title} · {label(job.status)}</option>)}
          </select></label>
          <p className="progress" role="status">{focused.progress || label(focused.status)}</p>
          <ol className="flow" aria-label="Production nodes">
            {Object.entries(focused.nodes || {}).map(([key, node]) => <li className={`node ${node.status}`} key={key} aria-current={node.status === 'running' ? 'step' : undefined}>
              <strong>{stages[key as keyof typeof stages] || label(key)}</strong><span>{label(node.status)}</span>
            </li>)}
          </ol>
          {details(focused)}
        </section> : <section className="panel"><p>New productions will appear here.</p><button className="primary" onClick={() => navigate('Create video')}>Create video</button></section>}
      </>}
      {screen === 'Video library' && <>
        <h1>Video library</h1>
        <p className="intro">Open a finished video, download it, or reuse a saved script.</p>
        <section className="panel library">
          {jobs.length === 0 && <p>Your videos and scripts will appear here.</p>}
          {jobs.map(job => <article key={job.id}>
            <div><h2>{job.title}</h2><p className="muted status-label">{label(job.status)}</p></div>
            <button className="secondary" onClick={() => { navigate('Live workflow'); setSelected(job.id); }}>{videoUrl(job) ? 'Open video' : 'View job'}</button>
          </article>)}
        </section>
      </>}
      {screen === 'Local models' && <>
        <h1>Local models</h1>
        <p className="intro">Check your installed models or connect a model server on this computer.</p>
        <section className="panel">
          <h2>{models?.builtin ? 'Built-in models' : 'Model server'}</h2>
          <p role="status">{models?.setup?.message || models?.message || 'Checking models…'}</p>
          <div className="actions">
            <button className="secondary" disabled={busy} onClick={() => void perform(checkModels)}>Check models</button>
            <button className="secondary" disabled={busy || !!running || models?.setup?.status === 'installing'}
              onClick={() => void perform(async () => {
                setModels(await request<Models>('setup', {}));
                setAddress('');
              })}>{models?.builtin && models.ready ? 'Verify or repair built-in models' : 'Set up built-in models'}</button>
          </div>
          <details>
            <summary>Connect a local model server</summary>
            <label>Server address<input type="url" value={address} onChange={event => setAddress(event.target.value)} placeholder="http://127.0.0.1:9099" /></label>
            <button className="secondary" disabled={busy || !!running || !address.trim()} onClick={() => void perform(async () => setModels(await request<Models>('models', { url: address })))}>Save and test</button>
          </details>
        </section>
      </>}
    </main>
  </div>;
}
