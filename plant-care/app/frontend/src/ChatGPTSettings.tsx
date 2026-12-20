import { useEffect, useRef, useState } from "react";
import { MessageCircle, RefreshCw } from "lucide-react";
import { ApiError, getSharing, saveSharing } from "./api";
import { useI18n } from "./i18n";
import type { ChatGPTSharing, HealthResponse } from "./types";

export function ChatGPTSettings({ refreshKey }: { refreshKey?: HealthResponse | null }) {
  const { t, locale } = useI18n();
  const [data, setData] = useState<ChatGPTSharing | null>(null);
  const [draft, setDraft] = useState<string[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const locked = useRef(false);

  useEffect(() => {
    if (locked.current) return;
    let active = true;
    setLoading(true);
    getSharing().then(result => {
      if (!active) return;
      setData(result);
      setMessage("");
      setError("");
      setConflict(false);
    }).catch(() => {
      if (active) setError("load");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [refreshKey, retry]);

  const saved = data?.plants.filter(p => p.shared).map(p => p.alias) ?? [];
  const selected = draft ?? saved;
  const state = data?.state;
  const busy = loading || saving;
  function edit(next: string[] | null) {
    const changed = next && (next.length !== saved.length || next.some(alias => !saved.includes(alias)));
    locked.current = Boolean(changed);
    setDraft(changed ? next : null);
    setMessage("");
  }
  function refresh() {
    if (draft && !window.confirm(t("chat.discard", "Discard your unsaved plant selection and reload?"))) return;
    edit(null);
    setConfirm(false);
    setRetry(value => value + 1);
  }
  async function save(aliases: string[]) {
    if (!data?.revision || busy || conflict) return;
    locked.current = true;
    setSaving(true);
    setError("");
    setMessage("");
    setConfirm(false);
    try {
      setData(await saveSharing(data.revision, aliases));
      setDraft(null);
      setMessage(aliases.length ? t("chat.saved", "Sharing saved.") : t("chat.revoked", "PlantCare access revoked."));
      locked.current = false;
    } catch (reason) {
      const stale = reason instanceof ApiError && reason.status === 409;
      setConflict(stale);
      setError(stale ? "conflict" : "save");
      locked.current = Boolean(draft);
    } finally {
      setSaving(false);
    }
  }

  const labels = {
    disabled: t("chat.off", "Off"),
    ingress_required: t("chat.ingress", "Home Assistant required"),
    setup: t("chat.setup", "Setup needed"),
    expired: t("chat.expired", "Access expired"),
    ready: t("chat.ready", "Sharing off"),
    sharing: t("chat.sharing", "Read-only sharing"),
  };
  function date(value: string) {
    return new Date(value).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" });
  }
  return (
    <section className="settings-card settings-card--wide chat-sharing" aria-labelledby="chat-title">
      <div className="chat-header">
        <h3 id="chat-title"><MessageCircle aria-hidden size={21} />ChatGPT</h3>
        {state && <span className="chat-state" data-active={state === "sharing"}>{labels[state]}</span>}
        <button type="button" className="icon-button" disabled={busy} onClick={refresh}
          aria-label={t("chat.refresh", "Refresh ChatGPT access")}><RefreshCw size={17} /></button>
      </div>
      {state === "ingress_required" && <p>{t("chat.open", "Open PlantCare inside Home Assistant with your personal account to manage sharing.")}</p>}
      {(state === "disabled" || state === "setup") && <>
        <p>{state === "disabled"
          ? t("chat.disabled", "ChatGPT access is disabled in the Home Assistant app configuration.")
          : t("chat.unavailable", "No usable sharing configuration was found for your Home Assistant account.")}</p>
        <details>
          <summary>{t("chat.how", "How to set up sharing")}</summary>
          <ol>
            <li>{t("chat.policy", "Ask the administrator to configure the secure connection, link your Google and Home Assistant accounts and allow specific plants.")}</li>
            <li>{t("chat.enable", "In Home Assistant, open Settings → Apps → Plant Care Dashboard → Configuration. Enable Read-only ChatGPT access, save and restart the app.")}</li>
            <li>{t("chat.choose", "Return here, choose plants and save. In ChatGPT, connect PlantCare and approve access with the linked Google account.")}</li>
          </ol>
        </details>
      </>}
      {state === "expired" && <p>{t("chat.renew", "Ask the administrator to renew your plant permissions, then refresh and select plants again.")}</p>}
      {data?.account && <div className="chat-body">
        <div>
          <dl>
            <dt>{t("chat.google", "Linked Google account")}</dt><dd><bdi dir="ltr">{data.account}</bdi></dd>
            {data.expires && <><dt>{t("chat.until", "Plant permission ends")}</dt><dd><bdi>{date(data.expires)}</bdi></dd></>}
            {state !== "expired" && <><dt>{t("chat.last", "Last data request")}</dt>
              <dd>{data.last_access ? <bdi>{date(data.last_access)}</bdi> : t("chat.none", "No requests yet")}</dd></>}
          </dl>
          {data.revision && <p>{t("chat.connect", "Connect PlantCare in ChatGPT and sign in with this Google account. ChatGPT can only read plant aliases, status and sensor readings.")}</p>}
        </div>
        {data.revision && <fieldset disabled={busy || conflict || confirm}>
          <legend>{t("chat.plants", "Plants to share")}</legend>
          {!data.plants.length && <p>{t("chat.empty", "No active plants available. Ask the administrator to check your plant list.")}</p>}
          {data.plants.map(({ alias, name }) => <label key={alias}>
            <input type="checkbox" checked={selected.includes(alias)} onChange={event =>
              edit(event.target.checked ? [...selected, alias] : selected.filter(value => value !== alias))} />
            <bdi>{name}</bdi><small><bdi dir="ltr">{alias}</bdi></small>
          </label>)}
        </fieldset>}
      </div>}
      {data?.revision && <div className="chat-actions">
        {confirm ? <>
          <p>{t("chat.warning", "Stop new requests for all plants immediately? Past ChatGPT replies will remain in your conversations.")}</p>
          <button type="button" className="secondary-button" onClick={() => setConfirm(false)}>{t("chat.cancel", "Cancel")}</button>
          <button type="button" className="secondary-button chat-remove" disabled={busy || conflict} onClick={() => void save([])}>{t("chat.stop", "Stop sharing now")}</button>
        </> : <>
          <button type="button" className="primary-button" disabled={!draft || busy || conflict || !selected.length}
            onClick={() => void save(selected)}>{t("chat.save", "Save sharing")}</button>
          {state === "sharing" && <button type="button" className="secondary-button chat-remove" disabled={busy || conflict}
            onClick={() => setConfirm(true)}>{t("chat.revoke", "Revoke access")}</button>}
          {draft && !selected.length && <p>{t("chat.all", "Use Revoke access to stop sharing all plants.")}</p>}
        </>}
      </div>}
      {(busy || message) && <p role="status">{loading ? t("chat.check", "Checking access…") : saving ? t("chat.saving", "Saving…") : message}</p>}
      {error && <p role="alert">{error === "conflict" ? t("chat.stale", "Permissions changed. Refresh ChatGPT access and review your selection.")
        : error === "load" ? t("chat.failed", "Could not check access. Refresh to try again.")
        : t("chat.unsaved", "Could not verify the change. Refresh to check before retrying.")}</p>}
    </section>
  );
}
