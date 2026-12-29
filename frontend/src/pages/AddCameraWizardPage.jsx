import React, { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import ReplacedBox from "../components/ReplacedBox.jsx";
import { api } from "../api.js";
import { LANGS, STRINGS } from "../i18n/setupStrings.js";
import { useLang } from "../i18n/index.jsx";

// Camera setup: every network action (scan, probe) runs on the site's edge agent through
// the command channel, so the cloud never needs to reach the shop network.

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const card = "rounded-card border border-slate-200 bg-white p-5 shadow-sm";
const btn = "rounded-control bg-indigo-600 px-4 py-2 text-sm font-bold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50";
const btnGhost = "rounded-control border border-slate-300 bg-white px-4 py-2 text-sm font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-50";
const input = "w-full rounded-control border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none";
const label = "mb-1 block text-xs font-bold text-slate-600";

async function runAgentCommand(agentId, kind, payload, timeoutMs = 120000) {
  const cmd = await api.createAgentCommand(agentId, kind, payload);
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    await sleep(1500);
    const c = await api.getAgentCommand(agentId, cmd.id);
    if (["done", "failed", "expired"].includes(c.status)) return c;
  }
  return { id: cmd.id, status: "failed", result: { ok: false, reason_code: "TIMEOUT" } };
}

function Fix({ t, code }) {
  if (!code) return null;
  return <p className="mt-1 text-xs text-rose-700">{t.fixes[code] || code}</p>;
}

// Same shape as parse_stream_link in edge_core/rtsp_library.py. Only used to label the link and to know whether it
// carries its own login; the server checks it again.
const LINK_RX = /^rtsp:\/\/(?:(.*)@)?(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{1,5}))?(\/\S*)?$/i;

export default function AddCameraWizardPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { lang, setLang } = useLang(); // shared with the rest of the app
  const t = STRINGS[lang] || STRINGS.en;
  const [step, setStep] = useState(0);
  const [showHelp, setShowHelp] = useState(false);
  const [err, setErr] = useState("");

  const { data: sitesData } = useQuery({ queryKey: ["sites"], queryFn: api.listSites });
  const { data: libData } = useQuery({ queryKey: ["rtsp-library"], queryFn: api.rtspLibrary });
  const sites = sitesData?.sites || [];
  const brands = libData?.brands || [];
  const [siteId, setSiteId] = useState("");
  useEffect(() => {
    if (!siteId && sites.length === 1) setSiteId(String(sites[0].id)); // one shop: nothing to choose
  }, [siteId, sites]);

  // step 2: pairing + agent
  const [pairing, setPairing] = useState(null);
  const { data: agentsData } = useQuery({
    queryKey: ["edge-agents"],
    queryFn: api.listAgents,
    refetchInterval: step === 1 ? 3000 : false,
  });
  const siteAgents = (agentsData?.edge_agents || []).filter((a) => String(a.site_id) === String(siteId));
  const [agentId, setAgentId] = useState(null);
  const agent = siteAgents.find((a) => a.id === agentId) || siteAgents.find((a) => a.online) || null;

  // step 3: devices
  const [scanState, setScanState] = useState("idle");
  const [devices, setDevices] = useState([]);
  const [selected, setSelected] = useState({});
  const [manual, setManual] = useState({ ip: "", brand: "", port: "", channels: "1", custom_path: "" });
  const [usbIndex, setUsbIndex] = useState("");
  const [usbGrid, setUsbGrid] = useState("1"); // cameras per side when the USB device is a DVR screen
  const [link, setLink] = useState("");
  const [linkErr, setLinkErr] = useState(false);

  // step 4: login + probe
  const [cred, setCred] = useState({ username: "", password: "", stream: "sub" });
  const [probing, setProbing] = useState(false);
  const [probeResults, setProbeResults] = useState([]);
  const [ownLogin, setOwnLogin] = useState({}); // device key -> {username, password} when it differs from the shared one

  // step 5/6
  const [names, setNames] = useState({});
  const [leftOut, setLeftOut] = useState({}); // result key -> true when the owner does not want this camera
  const [added, setAdded] = useState([]);
  const [adding, setAdding] = useState(false);
  const [testMsg, setTestMsg] = useState("");

  const chosen = useMemo(() => devices.filter((d) => selected[d.key]), [devices, selected]);
  const okResults = probeResults.filter((r) => r.result?.ok && r.has_stream && selected[r.device_key]);
  const perDevice = chosen.length > 1 || chosen.some((d) => d.link_login); // show a login choice for each device
  const needLogin = chosen.filter((d) => d.usb_index === undefined && !(d.link_login && !ownLogin[d.key]));

  function changeLang(id) {
    setLang(id);
  }

  async function getCode() {
    setErr("");
    try {
      setPairing(await api.issuePairingCode(siteId));
    } catch (e) {
      setErr(e.message);
    }
  }

  async function scan() {
    setErr("");
    setScanState("scanning");
    try {
      const c = await runAgentCommand(agent.id, "discover", {});
      if (c.status !== "done") {
        setErr(t.fixes[c.result?.reason_code] || t.fixes.TIMEOUT);
        setScanState("idle");
        return;
      }
      const found = (c.result?.devices || []).map((d) => ({
        key: `d-${d.ip}`,
        ip: d.ip,
        label: [d.brand_name, d.name || d.model_hint, d.ip, d.channels_hint ? `${d.channels_hint} ${t.channelsShort}` : null].filter(Boolean).join(" · "),
        brand: d.brand || "",
        rtsp_port: d.rtsp_ports?.[0] || null,
        onvif_xaddrs: d.onvif_xaddrs || [],
        onvif_id: d.onvif_id || null,
        mac: d.mac || null,
        channels: Math.max(1, Math.min(64, Number(d.channels_hint) || 1)), // DVR/NVR channel count from discovery
      }));
      setDevices((prev) => [...prev.filter((p) => !p.key.startsWith("d-")), ...found]);
      setSelected((prev) => ({ ...prev, ...Object.fromEntries(found.map((f) => [f.key, true])) }));
      setScanState("done");
    } catch (e) {
      setErr(t.fixes[e.reasonCode] || e.message);
      setScanState("idle");
    }
  }

  function addManual() {
    if (!manual.ip.trim()) return;
    const key = `m-${manual.ip.trim()}-${Date.now()}`;
    const b = brands.find((x) => x.id === manual.brand);
    setDevices((prev) => [
      ...prev,
      {
        key,
        ip: manual.ip.trim(),
        label: `${b ? b.name : t.brandUnknown} · ${manual.ip.trim()}`,
        brand: manual.brand,
        rtsp_port: manual.port ? Number(manual.port) : null,
        onvif_xaddrs: [],
        channels: Math.max(1, Math.min(64, Number(manual.channels) || 1)),
        custom_path: manual.custom_path.trim() || null,
      },
    ]);
    setSelected((prev) => ({ ...prev, [key]: true }));
    setManual({ ip: "", brand: "", port: "", channels: "1", custom_path: "" });
  }

  function addLink() {
    const text = link.trim();
    const m = text.match(LINK_RX);
    setLinkErr(!m);
    if (!m) return;
    const key = `l-${Date.now()}`;
    // Shown so two links to one recorder can be told apart. Some DVRs put the password in the path: hide it.
    const shownPath = (m[4] || "").replace(/((?:password|passwd|pwd|pass)=).*?(?=&|_channel=|_stream=|$)/gi, "$1****");
    setDevices((prev) => [...prev, { key, ip: m[2], label: `${t.linkLabel} · ${m[2]}${m[3] ? `:${m[3]}` : ""}${shownPath}`, stream_url: text, link_login: Boolean(m[1]), channels: 1 }]);
    setSelected((prev) => ({ ...prev, [key]: true }));
    setLink("");
  }

  function addUsb() {
    if (usbIndex === "") return;
    const key = `u-${usbIndex}`;
    setDevices((prev) => [...prev.filter((p) => p.key !== key), { key, usb_index: Number(usbIndex), grid: Number(usbGrid), label: `${t.usb} #${usbIndex}`, channels: Number(usbGrid) ** 2 }]);
    setSelected((prev) => ({ ...prev, [key]: true }));
  }

  // Each device is checked with its own login. A refused password stops that device only, and the same login is
  // never sent twice to one address in a run, so a recorder that is listed twice is not locked out.
  async function probeAll() {
    setErr("");
    setProbing(true);
    const before = probeResults.filter((r) => selected[r.device_key]);
    const results = [];
    const refused = new Set();
    const askOwn = [];
    const show = (extra = []) => setProbeResults([...results, ...extra]);
    try {
      for (const d of chosen) {
        const own = ownLogin[d.key];
        const login = own || (d.link_login ? { username: "", password: "" } : { username: cred.username, password: cred.password });
        const signature = JSON.stringify([login.username, login.password, cred.stream]);
        const earlier = before.filter((r) => r.device_key === d.key);
        if (earlier.length && earlier.every((r) => r.result?.ok && r.signature === signature)) {
          results.push(...earlier); // already connected with this login: leave it alone
          show();
          continue;
        }
        const row = { device_key: d.key, signature, status: "failed" };
        if (own && own.username && !own.password) {
          results.push({ ...row, key: `${d.key}-1`, label: d.label, result: { ok: false, reason_code: "OWN_LOGIN_NEEDED" } });
          show();
          continue;
        }
        const loginKey = d.link_login && !own ? `${d.ip}|${d.stream_url}` : `${d.ip}|${login.username}|${login.password}`;
        if (d.ip && refused.has(loginKey)) {
          results.push({ ...row, key: `${d.key}-1`, label: d.label, result: { ok: false, reason_code: "SAME_LOGIN_REFUSED" } });
          show();
          continue;
        }
        let channels = d.channels || 1;
        for (let ch = 1; ch <= channels; ch += 1) {
          const entryLabel = channels > 1 ? `${d.label} · Camera ${String(ch).padStart(2, "0")}` : d.label;
          const pending = { ...row, key: `${d.key}-${ch}`, label: entryLabel, status: "running" };
          show([pending]);
          let payload;
          if (d.usb_index !== undefined) payload = { usb_index: d.usb_index, grid: d.grid, cell: ch };
          else if (d.stream_url) payload = { stream_url: d.stream_url, ...login };
          else {
            payload = {
              ip: d.ip, ...login, stream: cred.stream, channel: ch,
              brand: d.brand || null, rtsp_port: d.rtsp_port, onvif_xaddrs: d.onvif_xaddrs,
              custom_path: d.custom_path || null, mac: d.mac || null, onvif_id: d.onvif_id || null,
            };
          }
          const c = await runAgentCommand(agent.id, "probe", payload, 90000);
          const done = { ...pending, status: c.status, command_id: c.id, has_stream: c.has_stream, result: c.result || {} };
          results.push(done);
          show();
          const code = done.result.reason_code;
          if (code === "WRONG_PASSWORD" || code === "NO_REPLY_AFTER_LOGIN") {
            refused.add(loginKey);
            askOwn.push(d.key);
            break;
          }
          if (["UNREACHABLE", "PASSWORD_REQUIRED", "USB_NOT_FOUND"].includes(code)) break; // the device's other channels will fail too
          // The recorder itself says how many cameras it has; a typed or guessed count may be too low.
          if (!d.custom_path) channels = Math.min(64, Math.max(channels, Number(done.result.onvif_cameras) || 1));
        }
      }
    } catch (e) {
      setErr(t.fixes[e.reasonCode] || e.message);
    } finally {
      setProbing(false);
      if (perDevice) {
        setOwnLogin((prev) => ({
          ...Object.fromEntries(askOwn.map((k) => [k, { username: cred.username, password: "" }])),
          ...prev, // keep what the owner already typed for a device
        }));
      }
      setNames((prev) => {
        const next = { ...prev };
        results.filter((r) => r.result?.ok).forEach((r, i) => { if (!next[r.key]) next[r.key] = `Camera ${i + 1}`; });
        return next;
      });
    }
  }

  async function addAll() {
    setErr("");
    setAdding(true);
    const created = [...added];
    try {
      for (const r of okResults) {
        if (leftOut[r.key] || created.some((c) => c.key === r.key)) continue;
        const cam = await api.addCameraFromProbe(siteId, { command_id: r.command_id, name: (names[r.key] || r.label).slice(0, 120) });
        created.push({ key: r.key, camera: cam });
        setAdded([...created]);
      }
      qc.invalidateQueries({ queryKey: ["cameras"] });
      setStep(5);
    } catch (e) {
      setErr(e.message);
    } finally {
      setAdding(false);
    }
  }

  async function sendTest() {
    setErr("");
    try {
      const res = await api.sendTestAlert(added[0].camera.id);
      setTestMsg(res.message);
    } catch (e) {
      setErr(e.message);
    }
  }

  const canNext = [
    Boolean(siteId),
    Boolean(agent?.online),
    chosen.length > 0,
    okResults.length > 0 && !probing,
    added.length > 0,
    true,
  ][step];

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t.title}</h1>
        <div className="flex items-center gap-2">
          <select className="rounded-control border border-slate-300 px-2 py-1.5 text-sm" value={lang} onChange={(e) => changeLang(e.target.value)} aria-label="Language">
            {LANGS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
          </select>
          <button type="button" className={btnGhost} onClick={() => setShowHelp((v) => !v)}>{t.needHelp}</button>
        </div>
      </div>

      <ol className="flex flex-wrap gap-2" aria-label="Progress">
        {t.steps.map((s, i) => (
          <li key={s} className={`rounded-full px-3 py-1 text-xs font-bold ${i === step ? "bg-indigo-600 text-white" : i < step ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-600"}`}>
            {i + 1}. {s}
          </li>
        ))}
      </ol>

      {showHelp && (
        <div className="rounded-card border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <ul className="list-disc space-y-1 pl-5">{t.help.map((h) => <li key={h}>{h}</li>)}</ul>
        </div>
      )}

      {err && <div role="alert" className="rounded-control border border-rose-200 bg-rose-50 px-4 py-2 text-sm text-rose-800">{err}</div>}

      {step === 0 && (
        <div className={card}>
          <label className={label} htmlFor="site">{t.chooseSite}</label>
          {sites.length === 0 ? <p className="text-sm text-slate-600">{t.noSites}</p> : (
            <select id="site" className={input} value={siteId} onChange={(e) => { setSiteId(e.target.value); setPairing(null); setAgentId(null); }}>
              <option value="">—</option>
              {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          )}
        </div>
      )}

      {step === 1 && (
        <div className={`${card} space-y-4`}>
          <h2 className="text-base font-bold text-slate-900">{t.connectTitle}</h2>
          <p className="text-sm text-slate-600">{t.connectHelp}</p>
          {!pairing ? <button type="button" className={btn} onClick={getCode}>{t.getCode}</button> : (
            <div className="grid gap-4 sm:grid-cols-[auto,1fr]">
              {pairing.qr_svg && <div className="h-40 w-40 rounded-control border border-slate-200 bg-white p-2" dangerouslySetInnerHTML={{ __html: pairing.qr_svg }} />}
              <div className="space-y-2">
                <div className="font-mono text-3xl font-bold text-slate-900" data-testid="pairing-code">{pairing.code}</div>
                <p className="text-xs text-slate-600">{t.codeExpires}</p>
                <p className="text-xs text-slate-600" data-testid="box-pair-hint">{t.runBox}</p>
                {libData?.windows_installer_url && (
                  <div className="space-y-1">
                    <a className={`${btn} inline-block`} href={libData.windows_installer_url} data-testid="windows-installer">{t.downloadWindows}</a>
                    <p className="text-xs text-slate-600">{t.downloadHelp}</p>
                  </div>
                )}
                <p className="text-xs font-bold text-slate-600">{t.runWindows}</p>
                <code className="block rounded-lg bg-slate-900 px-3 py-2 text-xs text-slate-100">camtrack-agent.exe --pair {pairing.code} --server {window.location.origin}</code>
                <p className="text-xs font-bold text-slate-600">{t.runDocker}</p>
                <code className="block break-all rounded-lg bg-slate-900 px-3 py-2 text-xs text-slate-100">docker run -d --restart unless-stopped --network host -v camtrack-agent:/data camtrack-agent --pair {pairing.code} --server {window.location.origin}</code>
              </div>
            </div>
          )}
          <div className={`rounded-control px-3 py-2 text-sm font-bold ${agent?.online ? "bg-emerald-50 text-emerald-800" : "bg-slate-50 text-slate-600"}`} data-testid="agent-status">
            {agent?.online ? `✓ ${t.agentOnline}: ${agent.name}` : t.waitingAgent}
          </div>
          <ReplacedBox siteId={siteId} />
          {siteAgents.length > 1 && (
            <div>
              <label className={label} htmlFor="agent">{t.agentPick}</label>
              <select id="agent" className={input} value={agent?.id || ""} onChange={(e) => setAgentId(Number(e.target.value))}>
                {siteAgents.map((a) => <option key={a.id} value={a.id}>{a.name} {a.online ? "●" : "○"}</option>)}
              </select>
            </div>
          )}
        </div>
      )}

      {step === 2 && (
        <div className={`${card} space-y-4`}>
          <h2 className="text-base font-bold text-slate-900">{t.findTitle}</h2>
          <button type="button" className={btn} onClick={scan} disabled={scanState === "scanning"}>{scanState === "scanning" ? t.scanning : t.scan}</button>
          {scanState === "done" && !devices.some((d) => d.key.startsWith("d-")) && <p className="text-sm text-slate-600">{t.noneFound}</p>}
          {devices.length > 0 && (
            <ul className="space-y-2" data-testid="device-list">
              {devices.map((d) => (
                <li key={d.key} className="flex items-center gap-3 rounded-control border border-slate-200 px-3 py-2 text-sm">
                  <input type="checkbox" checked={Boolean(selected[d.key])} onChange={(e) => setSelected((p) => ({ ...p, [d.key]: e.target.checked }))} aria-label={d.label} />
                  <span className="min-w-0 flex-1 break-words">{d.label}{d.channels > 1 ? ` (${d.channels})` : ""}</span>
                  {d.mac && <span className="font-mono text-xs text-slate-600">{d.mac}</span>}
                </li>
              ))}
            </ul>
          )}
          <details className="rounded-control border border-slate-200 p-3" open={scanState === "done" && devices.length === 0}>
            <summary className="cursor-pointer text-sm font-bold text-slate-700">{t.addManual}</summary>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div><label className={label} htmlFor="m-ip">{t.ip}</label><input id="m-ip" className={input} placeholder="192.168.1.20" value={manual.ip} onChange={(e) => setManual({ ...manual, ip: e.target.value })} /></div>
              <div>
                <label className={label} htmlFor="m-brand">{t.brand}</label>
                <select id="m-brand" className={input} value={manual.brand} onChange={(e) => setManual({ ...manual, brand: e.target.value })}>
                  <option value="">{t.brandUnknown}</option>
                  {brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>
              </div>
              <div><label className={label} htmlFor="m-port">{t.port}</label><input id="m-port" className={input} placeholder="554" value={manual.port} onChange={(e) => setManual({ ...manual, port: e.target.value })} /></div>
              <div>
                <label className={label} htmlFor="m-ch">{t.channels}</label>
                <input id="m-ch" className={input} type="number" min="1" max="64" value={manual.channels} onChange={(e) => setManual({ ...manual, channels: e.target.value })} />
                <p className="mt-1 text-xs text-slate-600">{t.channelsHelp}</p>
              </div>
              <div className="sm:col-span-2"><label className={label} htmlFor="m-path">{t.customPath}</label><input id="m-path" className={input} placeholder="/stream2" value={manual.custom_path} onChange={(e) => setManual({ ...manual, custom_path: e.target.value })} /></div>
            </div>
            <button type="button" className={`${btnGhost} mt-3`} onClick={addManual} disabled={!manual.ip.trim()}>{t.addToList}</button>
            <div className="mt-4 border-t border-slate-100 pt-3">
              <label className={label} htmlFor="m-link">{t.link}</label>
              <div className="flex items-start gap-2">
                <input id="m-link" className={input} type="text" autoComplete="off" spellCheck={false} placeholder="rtsp://192.168.1.20:554/stream1" value={link} onChange={(e) => { setLink(e.target.value); setLinkErr(false); }} aria-describedby="m-link-help" aria-invalid={linkErr} />
                <button type="button" className={`${btnGhost} shrink-0`} onClick={addLink} disabled={!link.trim()} data-testid="add-link">{t.addToList}</button>
              </div>
              <p id="m-link-help" className={`mt-1 text-xs ${linkErr ? "text-rose-700" : "text-slate-600"}`} role={linkErr ? "alert" : undefined}>{linkErr ? t.linkBad : t.linkHelp}</p>
            </div>
            <div className="mt-4 border-t border-slate-100 pt-3">
            <div className="flex flex-wrap items-end gap-2">
              <div><label className={label} htmlFor="usb">{t.usb}</label><input id="usb" className={input} type="number" min="0" max="9" placeholder="0" value={usbIndex} onChange={(e) => setUsbIndex(e.target.value)} /></div>
              <div>
                <label className={label} htmlFor="usb-grid">{t.usbGrid}</label>
                <select id="usb-grid" className={input} value={usbGrid} onChange={(e) => setUsbGrid(e.target.value)} aria-describedby="usb-help">
                  {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n * n}</option>)}
                </select>
              </div>
              <button type="button" className={btnGhost} onClick={addUsb} disabled={usbIndex === ""} data-testid="add-usb">{t.addToList}</button>
            </div>
            <p id="usb-help" className="mt-1 text-xs text-slate-600">{t.usbHelp}</p>
            </div>
          </details>
          <p className="text-xs text-slate-600">{chosen.length} {t.selected}</p>
        </div>
      )}

      {step === 3 && (
        <div className={`${card} space-y-4`}>
          <h2 className="text-base font-bold text-slate-900">{t.loginTitle}</h2>
          <p className="text-sm text-slate-600">{needLogin.length > 0 ? t.loginHelp : t.noLogin}</p>
          {needLogin.length > 0 && <div className="grid gap-3 sm:grid-cols-3">
            <div><label className={label} htmlFor="cu">{t.username}</label><input id="cu" className={input} autoComplete="off" value={cred.username} onChange={(e) => setCred({ ...cred, username: e.target.value })} /></div>
            <div><label className={label} htmlFor="cp">{t.password}</label><input id="cp" className={input} type="password" autoComplete="new-password" value={cred.password} onChange={(e) => setCred({ ...cred, password: e.target.value })} /></div>
            <div>
              <label className={label} htmlFor="cs">{t.quality}</label>
              <select id="cs" className={input} value={cred.stream} onChange={(e) => setCred({ ...cred, stream: e.target.value })}>
                <option value="sub">{t.sub}</option>
                <option value="main">{t.main}</option>
              </select>
            </div>
          </div>}
          {perDevice && (
            <ul className="space-y-2" data-testid="device-logins">
              {chosen.filter((d) => d.usb_index === undefined).map((d) => {
                const own = ownLogin[d.key];
                const set = (patch) => setOwnLogin((p) => ({ ...p, [d.key]: { ...p[d.key], ...patch } }));
                return (
                  <li key={d.key} className="rounded-control border border-slate-200 p-3 text-sm">
                    <label className="flex min-h-touch items-center gap-3">
                      <input type="checkbox" checked={Boolean(own)} disabled={probing} onChange={(e) => setOwnLogin((p) => {
                        const next = { ...p };
                        if (e.target.checked) next[d.key] = { username: cred.username, password: "" };
                        else delete next[d.key];
                        return next;
                      })} />
                      <span className="min-w-0 break-words"><b>{d.label}</b> · {t.ownLogin}</span>
                    </label>
                    {d.link_login && !own && <p className="text-xs text-slate-600">{t.linkHasLogin}</p>}
                    {own && (
                      <div className="mt-2 grid gap-3 sm:grid-cols-2">
                        <div><label className={label} htmlFor={`ou-${d.key}`}>{t.username}</label><input id={`ou-${d.key}`} className={input} autoComplete="off" value={own.username} onChange={(e) => set({ username: e.target.value })} /></div>
                        <div><label className={label} htmlFor={`op-${d.key}`}>{t.password}</label><input id={`op-${d.key}`} className={input} type="password" autoComplete="new-password" value={own.password} onChange={(e) => set({ password: e.target.value })} /></div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          <button type="button" className={btn} onClick={probeAll} disabled={probing}>{probing ? `${t.checking}…` : t.checkAll}</button>
          <ul className="grid gap-3 sm:grid-cols-2" data-testid="probe-results">
            {probeResults.map((r) => {
              const v = r.result?.verification || {};
              return (
                <li key={r.key} className="rounded-control border border-slate-200 p-3 text-sm">
                  <div className="break-words font-bold text-slate-900">{r.label}</div>
                  {r.status === "running" && <div className="text-slate-600">{t.checking}…</div>}
                  {r.status !== "running" && r.result?.ok && (
                    <>
                      {v.thumbnail_b64 && <img alt={r.label} className="mt-2 w-full rounded-lg" src={`data:image/jpeg;base64,${v.thumbnail_b64}`} />}
                      <div className="mt-1 text-emerald-700">✓ {t.ok} · {v.resolution} · {v.fps ?? "?"} FPS · {t.placement} {v.placement?.placement_score ?? "?"}/100</div>
                      {v.quality_warning && <Fix t={t} code="LOW_QUALITY" />}
                    </>
                  )}
                  {r.status !== "running" && !r.result?.ok && (
                    <>
                      <div className="text-rose-700">✗ {t.failed}</div>
                      <Fix t={t} code={r.result?.reason_code || (r.status === "expired" ? "AGENT_OFFLINE" : "TIMEOUT")} />
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {step === 4 && (
        <div className={`${card} space-y-3`}>
          <h2 className="text-base font-bold text-slate-900">{t.nameTitle}</h2>
          {okResults.map((r) => (
            <div key={r.key} className="flex items-center gap-3">
              <input type="checkbox" checked={!leftOut[r.key]} disabled={adding || added.some((a) => a.key === r.key)} onChange={(e) => setLeftOut((p) => ({ ...p, [r.key]: !e.target.checked }))} aria-label={`${t.include}: ${r.label}`} />
              {r.result?.verification?.thumbnail_b64 && <img alt="" className="h-12 w-20 rounded object-cover" src={`data:image/jpeg;base64,${r.result.verification.thumbnail_b64}`} />}
              <input className={input} placeholder={t.namePlaceholder} value={names[r.key] || ""} disabled={leftOut[r.key]} onChange={(e) => setNames({ ...names, [r.key]: e.target.value })} aria-label={r.label} />
              {added.some((a) => a.key === r.key) && <span className="text-xs font-bold text-emerald-700">✓ {t.added}</span>}
            </div>
          ))}
          <button type="button" className={btn} onClick={addAll} disabled={adding || okResults.every((r) => leftOut[r.key])}>{t.addCameras}</button>
        </div>
      )}

      {step === 5 && (
        <div className={`${card} space-y-3`}>
          <h2 className="text-base font-bold text-slate-900">{t.testTitle}</h2>
          <button type="button" className={btn} onClick={sendTest} disabled={!added.length}>{t.sendTest}</button>
          {testMsg && <p className="rounded-control bg-slate-50 px-3 py-2 text-sm text-slate-700" data-testid="test-alert-message">{testMsg}</p>}
          <p className="text-sm text-emerald-800">{t.done}</p>
          <button type="button" className={btnGhost} onClick={() => nav("/sites")}>{t.finish}</button>
        </div>
      )}

      {step < 5 && (
        <div className="flex justify-between">
          <button type="button" className={btnGhost} onClick={() => setStep((s) => Math.max(0, s - 1))} disabled={step === 0}>{t.back}</button>
          {step !== 4 && <button type="button" className={btn} onClick={() => setStep((s) => s + 1)} disabled={!canNext}>{t.next}</button>}
        </div>
      )}
    </div>
  );
}
