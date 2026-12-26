export const reasons = [
  "Cannot find password settings", "Autofill unavailable", "Generator unavailable",
  "Password update failed", "Verification failed", "SSO or passwordless", "Other incompatibility"
];

export function destination(site, rule) {
  return rule.settingsUrl || site.url;
}

export function makeDirectory(catalogue) {
  const byHost = new Map();
  for (const [name, rule] of Object.entries(catalogue)) {
    for (const address of [rule.settingsUrl,rule.signInUrl].filter(Boolean)) {
      const target = new URL(address);
      if (target.protocol !== "https:" || !(target.host===name || target.host.endsWith("."+name)) || target.username || target.password)
        throw Error("Invalid catalogue target");
    }
    byHost.set(name, {...rule, name});
  }
  return (host,domain) => byHost.get(host) || byHost.get(domain) || {name:host,status:"Unknown"};
}

export function webHost(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.host : "";
  } catch { return ""; }
}

export function matchingSite(item, host) {
  if (!host) return undefined;
  return item.sites.find(s=>webHost(s.url)===host) ||
    item.sites.find(s=>{
      if (!s.subdomains || !s.domain) return false;
      const port=new URL(s.url).port;
      const base=s.domain+(port ? ":"+port : "");
      return host===base || host.endsWith("."+base);
    });
}

export function related(a,b) {
  return a.sites.some(s=>b.sites.some(t=>webHost(s.url)===webHost(t.url) ||
    (s.domain && s.domain===t.domain)));
}

export function issue(domain, reason, version) {
  if (!/^[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}$/.test(domain) || !reasons.includes(reason))
    throw Error("This site cannot be reported.");
  const params = new URLSearchParams({
    title: "Compatibility: " + domain,
    body: [domain, reason, "Rotation Assistant " + version].join("\n")
  });
  return "https://github.com/corrin/op-cleanup/issues/new?" + params;
}

export function order(items, mode, host="") {
  const matches = new Set(items.filter(i=>matchingSite(i,host)));
  return items.filter(i=>!i.archived || matches.has(i)).sort((a,b) => {
    const priority = Number(matches.has(b)) - Number(matches.has(a));
    if (priority) return priority;
    const delta = Date.parse(a.modified) - Date.parse(b.modified);
    return (mode === "name" ? 0 : mode === "old" ? delta : -delta) ||
      a.title.localeCompare(b.title) || a.key.localeCompare(b.key);
  });
}

// Chrome serializes this function into the isolated world of the selected tab.
export function assistChange(mayOpen, site, token, change) {
  const reddit=site==="reddit.com";
  if (reddit ? location.origin!=="https://www.reddit.com" || !/^\/settings\/?$/.test(location.pathname)
             : site!=="adobe.com" || location.origin!=="https://account.adobe.com" || !/^\/security\/?$/.test(location.pathname))
    return "away";
  const roots=[document];
  if (reddit) for (const root of roots)
    for (const el of root.querySelectorAll("*")) if (el.shadowRoot) roots.push(el.shadowRoot);
  const all=selector=>roots.flatMap(root=>[...root.querySelectorAll(selector)]);
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility==="visible";
  const notices = all('[role=alert],[role=status],[aria-live=polite],[aria-live=assertive],h1,h2,h3').filter(visible);
  const messages = notices.map(el=>el.textContent.trim());
  if (messages.some(t=>/incorrect (?:current )?password|password is incorrect/i.test(t))) return "incorrect_password";
  if (messages.some(t=>/password (?:change failed|was not changed)|could(?:n.t| not) (?:change|update) (?:your )?password/i.test(t))) return "rejected";
  if (all("input[type=password][aria-invalid=true]").some(visible) ||
      messages.some(t=>/error|failed|unable to|try again|too many|denied|does not match|invalid|something went wrong/i.test(t))) return "error";
  if (messages.some(t=>/^(?:your )?password (?:has been |was )?(?:successfully )?(?:changed|updated)(?: successfully)?[.!]?$/i.test(t))) return reddit && !(globalThis.changeToken===token && globalThis.changeSubmitted) ? "unknown" : "success";
  if (notices.some(el=>el.getAttribute("role")==="alert" && el.textContent.trim())) return "alert";
  const fields = all('input[type=password]').filter(visible);
  if (reddit && (fields.length || all("#password-rpl-modal-card").some(visible))) {
    if (globalThis.changeToken===token && globalThis.changeSubmitted) return "submitted";
    const inside=(node,id)=>{
      for (;node;node=node.parentElement || node.getRootNode().host) if (node.id===id) return true;
      return false;
    };
    const inputs=["current","new","verify"].map(part=>
      fields.filter(f=>inside(f,"settings-password-modal-"+part+"-password") && inside(f,"password-rpl-modal-card")));
    const saves=all("button").filter(b=>visible(b) && inside(b,"password-rpl-modal-card") && b.textContent.trim()==="Save");
    if (inputs.some(group=>group.length!==1) || saves.length!==1 || new Set(inputs.flat()).size!==3) return "unknown";
    const users=new Set();
    for (const app of all("shreddit-app[username]")) users.add(app.getAttribute("username").toLowerCase());
    for (const link of all('header a[href], #user-drawer a[href], reddit-header-action-items a[href]')) {
      const name=new URL(link.href).pathname.match(/^\/user\/([\w-]+)\/?$/i);
      if (name && new URL(link.href).origin===location.origin) users.add(name[1].toLowerCase());
    }
    for (const link of all('a[href*="/user/"][href*="/communities"]')) {
      const name=link.pathname.match(/^\/user\/([\w-]+)\/communities\/?$/i);
      if (name && link.origin===location.origin && link.textContent.trim()==="Manage Communities")
        users.add(name[1].toLowerCase());
    }
    const [user]=users;
    if (!user || users.size!==1) return "identity";
    if (!change) return {user};
    if (change.user!==user || !change.current || !change.replacement) return "identity";
    const values=[change.current,change.replacement,change.replacement];
    const nodes=inputs.flat();
    if (nodes.some(f=>f.disabled || f.readOnly)) return "unknown";
    nodes.forEach((field,index)=>{
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(field,values[index]);
      field.dispatchEvent(new Event("input",{bubbles:true,composed:true}));
      field.dispatchEvent(new Event("change",{bubbles:true,composed:true}));
    });
    const [save]=saves;
    return (async()=>{
      for (let n=0;n<40;n++) {
        await new Promise(resolve=>setTimeout(resolve,100));
        if (!visible(save) || nodes.some((f,i)=>!visible(f) || f.value!==values[i] || !f.validity.valid) ||
            location.origin!=="https://www.reddit.com" || !/^\/settings\/?$/.test(location.pathname) ||
            document.hidden || all('[role=alert],[aria-invalid=true]').some(visible)) return "error";
        if (!save.disabled && save.getAttribute("aria-disabled")!=="true") {
          globalThis.changeToken=token;
          globalThis.changeSubmitted=true;
          save.click();
          return "submitted";
        }
      }
      return "error";
    })();
  }
  if (fields.length) return fields.length>1 || fields[0].autocomplete==="new-password" ? "new" : "current";
  if (!mayOpen || all('dialog,[role=dialog]').some(visible)) return "waiting";
  const buttons = all('button').filter(b=>{
    if (!visible(b) || b.disabled || b.form || b.closest("form") || b.getAttribute("aria-disabled")==="true") return false;
    if (reddit) return /^Open modal to change setting: Password$/i.test((b.getAttribute("aria-label") || b.textContent).trim());
    if (/^change password$/i.test(b.getAttribute("aria-label") || b.textContent.trim())) return true;
    if (!/^change$/i.test(b.textContent.trim())) return false;
    const section = b.closest("section,article,[role=region],li");
    if (!section || section.querySelectorAll("button").length!==1) return false;
    const headings = section.querySelectorAll("h1,h2,h3,h4,[role=heading]");
    return headings.length===1 && /^password$/i.test(headings[0].textContent.trim());
  });
  if (buttons.length!==1) return reddit ? (buttons.length ? "unknown" : "waiting") : "manual";
  buttons[0].click();
  return "opened";
}

// The isolated script reports events only. No form values or page text leave the tab.
export function signInSignal(token, user) {
  const roots=[document];
  if (location.origin==="https://www.reddit.com") for (const root of roots)
    for (const el of root.querySelectorAll("*")) if (el.shadowRoot) roots.push(el.shadowRoot);
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility==="visible";
  const shown = selector => roots.flatMap(root=>[...root.querySelectorAll(selector)]).filter(visible);
  if (shown('[role=alert],[aria-invalid=true]').length) return "warning";
  const passwords = shown('input[type=password]');
  if (passwords.length===1 && passwords[0].autocomplete!=="new-password") {
    const form=passwords[0].form;
    let control=form?.method==="post" ? form : null;
    if (!control && location.origin==="https://www.reddit.com") {
      const container=el=>{
        for (;el;el=el.parentElement || el.getRootNode().host)
          if (el.matches("faceplate-form")) return el;
      };
      const group=container(passwords[0]);
      const buttons=shown('button[type=button]').filter(b=>group && container(b)===group &&
        /^log in$/i.test((b.getAttribute("aria-label") || b.textContent).trim()));
      if (buttons.length===1) control=buttons[0];
    }
    if (control && (globalThis.rotationAttempt!==token || globalThis.rotationControl!==control)) {
      globalThis.rotationAttempt=token;
      globalThis.rotationControl=control;
      const event=control===form ? "submit" : "click";
      const sent=e=>{
        if (e.isTrusted && visible(passwords[0]) && globalThis.rotationAttempt===token && globalThis.rotationControl===control)
          chrome.runtime.sendMessage({submitted:token}).catch(()=>{});
      };
      control.addEventListener(event,sent,{once:true,capture:true});
      setTimeout(()=>control.removeEventListener(event,sent,true),180000);
    }
    return "password";
  }
  if (passwords.length || shown('input[autocomplete=one-time-code]').length) return "unknown";
  if (user) return roots.some(root=>[...root.querySelectorAll("shreddit-app[username]")].some(app=>app.getAttribute("username").toLowerCase()===user) ||
    [...root.querySelectorAll('header a[href], a[href*="/user/"][href*="/communities"]')].some(a=>a.origin===location.origin && (a.pathname.toLowerCase().replace(/\/$/,"")==="/user/"+user || (a.textContent.trim()==="Manage Communities" && a.pathname.toLowerCase().replace(/\/$/,"")==="/user/"+user+"/communities")))) ? "authenticated" : "unknown";
  if (shown('button,a,[role=menuitem]').some(el=>/^(sign out|log out|logout)$/i.test((el.getAttribute("aria-label")||el.textContent).trim())))
    return "authenticated";
  return "unknown";
}
