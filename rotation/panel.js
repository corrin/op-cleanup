import {destination, issue, order, reasons, webHost, matchingSite, makeDirectory, related, assistChange, signInSignal} from "./model.js";

const $ = id => document.getElementById(id);
const catalogue = await (await fetch("sites.json")).json();
$("ext").textContent = chrome.runtime.id;
const version = chrome.runtime.getManifest().version;
let port, scope, items = [], records = {}, loading;
const loadError = "Could not load the complete 1Password queue. Try again.";
const message = text => $("notice").textContent = text;
const state = i => records[i.key] || {};
const lookup = makeDirectory(catalogue);
function ruleOf(site) {
  const name=webHost(site?.url);
  if (!name || new URL(site.url).port || new URL(site.url).protocol==="http:") return {name,status:"Manual"};
  return lookup(name,site.domain);
}
const selected = (site,record) => new URL(site.url).origin===record.selectedOrigin || site.url===record.selectedUrl;
let watch, sequence=0, pending;
function cancelCheck() {
  pending?.finish(null);
}
function requestItem(item,action,extra={}) {
  return new Promise(resolve=>{
    const nonce=++sequence;
    const timer=setTimeout(()=>finish(null),item.canActivate ? 230000 : 30000);
    function finish(result) {
      clearTimeout(timer);
      pending=null;
      resolve(result);
    }
    pending={nonce,finish,item};
    port.postMessage({action,vault:item.vault,id:item.id,nonce,...extra});
  });
}
function stopWatch() {
  clearInterval(watch?.interval);
  clearTimeout(watch?.timeout);
  watch=null;
  $("browse").inert=$("sort").disabled=$("refresh").disabled=false;
}
async function checked(data) {
  if (data.check===pending?.nonce) return pending.finish(data);
  if (!watch || data.check!==watch.nonce) return;
  const {item,halt,tabId,origin,label}=watch;
  const next=data.overview;
  if (next?.id!==item.id || !next.sites.some(s=>selected(s,state(item))) ||
      !(Date.parse(next.modified)>Date.parse(item.modified))) {
    halt(label+" reported success, but the saved login update is unconfirmed. Check 1Password before signing out.");
    return;
  }
  stopWatch();
  item.modified=next.modified;
  item.archived=false;
  if (await save(item,{status:"Awaiting verification",observed:true})) {
    verifyLogin(tabId,item,origin);
    render();
  }
}

chrome.runtime.onMessage.addListener((event,sender)=>{
  if (watch?.token && event.submitted===watch.token && sender.tab?.id===watch.tabId &&
      sender.frameId===0 && watch.accepts(sender.url)) watch.submitted=true;
});

function verifyLogin(tabId,item,origin,user=null) {
  stopWatch();
  const accepts=url=>new URL(url).origin===origin ||
    (origin==="https://account.adobe.com" && new URL(url).protocol==="https:" && webHost(url).endsWith(".adobe.com"));
  const task=watch={item,tabId,accepts,token:crypto.randomUUID()};
  function end(reason) {
    if (watch!==task) return;
    if (origin==="https://www.reddit.com") port.postMessage({action:"reddit_event",stage:"signin_unconfirmed"});
    stopWatch();
    message(reason);
    render();
  }
  task.timeout=setTimeout(()=>end("No fresh sign-in detected. This login remains unverified."),180000);
  task.interval=setInterval(async()=>{
    if (task.busy) return;
    task.busy=true;
    try {
      const tab=await chrome.tabs.get(tabId);
      if (watch!==task || !tab.active || tab.status==="loading") return;
      if (!accepts(tab.url)) return end("Sign-in left the approved site. Verification stopped.");
      const [reply]=await chrome.scripting.executeScript({target:{tabId},func:signInSignal,args:[task.token,user]});
      if (watch!==task) return;
      if (reply.result==="warning") return end("Sign-in warning detected. Check the site.");
      if (reply.result==="password" && task.submitted && !task.waiting) task.waiting=Date.now();
      if (reply.result==="password" && Date.now()-task.waiting>5000) return end("Sign-in did not complete. Check the website.");
      if (reply.result==="authenticated" && task.submitted && new URL(tab.url).origin===origin) {
        if (origin==="https://www.reddit.com") port.postMessage({action:"reddit_event",stage:"signin_observed"});
        stopWatch();
        await save(item,{status:"Verified",verified:Date.now(),reason:""},true);
      }
    } catch {end("Could not observe sign-in. This login remains unverified.");}
    finally {task.busy=false;}
  },750);
}

function watchChange(tabId,i,rule) {
  stopWatch();
  const {origin}=new URL(rule.settingsUrl);
  const label=rule.name==="reddit.com" ? "Reddit" : "Adobe";
  const task = watch = {tabId,item:i,origin,label,attempt:crypto.randomUUID(),opened:false,busy:false,started:Date.now()};
  const halt = reason => {
    if (watch!==task) return;
    stopWatch();
    message(reason+(task.staged ? " Check Pending Reddit password in 1Password before retrying." : ""));
    render();
  };
  task.halt=halt;
  task.interval=setInterval(async()=>{
    if (task!==watch || task.busy) return;
    if (Date.now()-task.started>180000) return halt("Timed out. Password change unconfirmed.");
    task.busy=true;
    try {
      const tab=await chrome.tabs.get(tabId);
      if (watch!==task) return;
      if (!tab.active || tab.status==="loading") return;
      if (new URL(tab.url).origin!==origin) {
        if (task.opened || rule.name!=="adobe.com" || !webHost(tab.url).endsWith(".adobe.com")) return halt("Left settings. Password change unconfirmed.");
        if ($("hint")) $("hint").textContent="Complete Adobe sign-in with 1Password. Waiting for account.adobe.com.";
        return;
      }
      const [result]=await chrome.scripting.executeScript({
        target:{tabId},func:assistChange,args:[!task.opened,rule.name,task.attempt]
      });
      if (task!==watch) return;
      let signal=result.result;
      if (label==="Reddit" && typeof signal==="string" && signal!=="waiting" && task.lastSignal!==signal) {
        task.lastSignal=signal;
        port.postMessage({action:"reddit_event",stage:signal});
      }
      if (label==="Reddit" && new URL(tab.url).pathname.startsWith("/login")) return halt("Sign in to Reddit, then try again.");
      if (signal==="identity") return halt("Could not identify the signed-in Reddit account.");
      if (label==="Reddit" && signal?.user) {
        if (task.staged) return halt("Reddit changed the form. Submission unconfirmed.");
        task.user=signal.user;
        task.locked=true;
        $("browse").inert=$("sort").disabled=$("refresh").disabled=true;
        render();
        if ($("hint")) $("hint").textContent="Generating and saving a recovery copy in 1Password…";
        const prepared=await requestItem(i,"prepare",{token:task.attempt,user:signal.user});
        if (watch!==task) return;
        if (!prepared?.replacement) {
          const reason=prepared?.failed==="identity" ? "The signed-in Reddit account doesn’t match this login." :
            prepared?.failed==="pending" ? "Review Pending Reddit password in 1Password before starting again." :
            "Could not prepare the new password in 1Password. Nothing submitted.";
          return halt(reason+(prepared?.attempt ? " Log reference "+prepared.attempt+"." : ""));
        }
        task.staged=true;
        const [submission]=await chrome.scripting.executeScript({
          target:{tabId,documentIds:[result.documentId]},func:assistChange,
          args:[false,rule.name,task.attempt,{user:signal.user,current:prepared.current,replacement:prepared.replacement}]
        });
        if (watch!==task) return;
        if (submission.result!=="submitted") return halt("Reddit’s form changed or could not be submitted.");
        task.formSeen=true;
        task.lastSignal=signal="submitted";
        port.postMessage({action:"reddit_event",stage:signal});
      }
      if (signal==="incorrect_password") return halt(label+" reported an incorrect password.");
      if (signal==="rejected") return halt(label+" rejected the password change. Check 1Password before retrying.");
      if (["alert","error","away","unknown"].includes(signal)) return halt("Unexpected screen or warning. Password change unconfirmed.");
      if (signal==="success") {
        if (!task.formSeen) return halt("Unexpected success message. Check which account changed.");
        clearInterval(task.interval);
        task.nonce=++sequence;
        if (label==="Reddit") {
          if (!task.staged) return halt("Unexpected Reddit confirmation.");
          if ($("hint")) $("hint").textContent="Reddit accepted the change. Saving in 1Password…";
          const result=await requestItem(i,"commit",{token:task.attempt});
          if (watch!==task) return;
          if (result?.failed==="sdk_password_readback") {
            task.staged=false;
            return halt("Reddit accepted the change. 1Password accepted the update, but the saved password could not be verified. Stay signed in. Log reference "+result.attempt+".");
          }
          if (result?.overview?.id!==i.id) return halt("Reddit changed the password. 1Password update unconfirmed."+
            (result?.attempt ? " Log reference "+result.attempt+"." : ""));
          i.modified=result.overview.modified;
          stopWatch();
          if (await save(i,{status:"Awaiting verification",observed:true})) {
            verifyLogin(tabId,i,origin,task.user);
            render();
          }
          return;
        }
        task.timeout=setTimeout(()=>halt(label+" reported success. Could not confirm the 1Password update."),30000);
        if ($("hint")) $("hint").textContent=label+" reported success. Checking 1Password…";
        port.postMessage({action:"check",vault:i.vault,id:i.id,nonce:task.nonce});
        return;
      }
      if (["opened","current","new"].includes(signal)) task.opened=true;
      if (signal==="new") task.formSeen=true;
      if (signal==="waiting" && !task.opened && Date.now()-task.started>12000)
        return halt("Could not find the password control. Check the signed-in account.");
      const hints={submitted:"Waiting for Reddit to confirm the change…",current:"Fill your current password with 1Password and continue.",
        new:"Check the account and save the new password in 1Password before submitting.",
        manual:"In Adobe’s Password section, choose Change.",
        opened:label==="Adobe" ? "Complete Adobe’s identity check." : "Opening Reddit’s password form…"};
      if (hints[signal] && $("hint")) $("hint").textContent=hints[signal];
    } catch { halt("Cannot monitor the settings tab. Password change unconfirmed."); }
    finally { task.busy=false; }
  },label==="Reddit" ? 500 : 1500);
}

let host = "", choice, saving = false, epoch=0;
const ongoing = i => ["In progress","Awaiting verification"].includes(state(i).status);
const siteOf = i => (!ongoing(i) && matchingSite(i,host)) ||
  i.sites.find(s=>selected(s,state(i))) || i.sites[state(i).siteIndex || 0] || i.sites[0];
const status = i => state(i).status || (ruleOf(siteOf(i)).status === "Unsupported" ? "Unsupported" : "Pending");
const date = value => new Date(value).toLocaleDateString();
const open = url => chrome.tabs.create({url});
function el(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
function button(parent, title, fn, primary=false) {
  const node = el(parent, "button", title);
  node.onclick = fn;
  if (primary) node.className = "primary";
  return node;
}
function select(parent, label, values) {
  const node = el(parent, "select", "");
  node.setAttribute("aria-label", label);
  node.replaceChildren(...values.map(v => new Option(v)));
  return node;
}
function disconnect(text="Disconnected.", setup=false) {
  if (watch?.staged) text+=" Check Pending Reddit password in 1Password before retrying.";
  $("setup").hidden=!setup;
  $("setup").open=setup;
  stopWatch();
  $("connection").open=false;
  cancelCheck();
  port?.disconnect();
  port = null;
  items = [];
  epoch++;
  host = "";
  clearTimeout(loading);
  loading=null;
  records = {};
  scope = null;
  for (const id of ["list","card","count"]) $(id).replaceChildren();
  $("search").value = "";
  $("queue").hidden = document.querySelector("main").hidden = true;
  $("start").hidden = false;
  message(text);
}

async function observeTab(force=false) {
  if (!port || $("queue").hidden) return;
  const token = ++epoch;
  let tab;
  try { [tab] = await chrome.tabs.query({active:true,currentWindow:true}); }
  catch {return disconnect("Chrome could not identify the active tab. Reconnect to retry.");}
  if (!port || token!==epoch || $("queue").hidden) return;
  const next = webHost(tab?.url);
  if (!force && next===host) return;
  host = next;
  $("search").value="";
  $("filter").value="Active";
  choice = null;
  message("");
  render();
}
chrome.tabs.onActivated.addListener(()=>observeTab());
chrome.tabs.onUpdated.addListener((id,change,tab)=>{
  if (tab.active && (change.url || change.status==="complete")) observeTab();
});
$("close").onclick = () => disconnect();
$("refresh").onclick = load;
function load() {
  cancelCheck();
  stopWatch();
  epoch++;
  items = [];
  choice = null;
  $("connection").open=false;
  $("queue").hidden = $("refresh").disabled = true;
  $("card").replaceChildren();
  $("list").replaceChildren();
  message(scope ? "Loading logins…" : "Approve access in 1Password if prompted.");
  loading=setTimeout(()=>disconnect(loadError),90000);
  port.postMessage({action:"list"});
}

function connect() {
  if (port) return;
  $("start").hidden = true;
  const setup=()=>disconnect("Check the Windows helper setup.",true);
  const authorize=()=>disconnect("Open 1Password, sign in or unlock it, then retry.");
  try { port = chrome.runtime.connectNative("com.opcleanup.rotation"); }
  catch { return setup(); }
  const active=port;
  active.onDisconnect.addListener(() => {
    const error=chrome.runtime.lastError?.message;
    if (active!==port) return;
    if (/not found|forbidden|failed to start/i.test(error)) return setup();
    disconnect(loading ? loadError : "1Password disconnected.");
  });
  active.onMessage.addListener(data=>receive(data).catch(()=>{if (port===active) disconnect(loadError);}));
  async function receive(data) {
    if (port !== active) return;
    if (data.error==="setup") return setup();
    if (data.error==="authorization") return authorize();
    if (data.error) return disconnect(loadError);
    if (data.authorized) return message("Loading logins…");
    if (data.progress && pending && data.nonce===pending.nonce) {
      const text={cli_read:"Checking the archived login. Approve 1Password CLI if prompted.",
        cli_activate:"Unarchiving in 1Password…"}[data.progress];
      if (text) message(text);
      return;
    }
    if (data.check) return checked(data);
    if (data.rows && loading) {items.push(...data.rows);return;}
    if (!loading || !data.done || !data.scope || data.count!==items.length)
      return disconnect(loadError);
    scope=data.scope;
    for (const i of items) {
      if (!i.vault || !i.id || typeof i.title!=="string" || !Array.isArray(i.sites) ||
          !Number.isFinite(Date.parse(i.modified))) return disconnect(loadError);
      if (i.sites.some(s=>!webHost(s.url))) return disconnect(loadError);
      i.key=scope+":"+i.vault+":"+i.id;
    }
    if (new Set(items.map(i=>i.key)).size!==items.length) return disconnect(loadError);
    const stored=await chrome.storage.local.get(null);
    if (active!==port) return;
    records=stored;
    const stale=items.filter(i=>ongoing(i) && !i.sites.some(site=>selected(site,state(i))));
    if (stale.length) {
      await chrome.storage.local.remove(stale.map(i=>i.key));
      if (active!==port) return;
      for (const i of stale) delete records[i.key];
    }
    clearTimeout(loading);
    loading=null;
    $("sort").value=records[scope+":sort"] || "old";
    $("refresh").disabled = $("queue").hidden = document.querySelector("main").hidden = false;
    await observeTab(true);
  }
  load();
}
$("connect").onclick=connect;

async function save(i, change, advance=false) {
  if (saving || !port) return false;
  const connection = port, key = i.key;
  const updated = {...state(i),...change};
  saving = true;
  try {
    await chrome.storage.local.set({[key]:updated});
    if (connection !== port || !items.includes(i)) return false;
    records[key] = updated;
    choice = advance ? null : i.key;
    $("filter").value = "Active";
    $("search").value="";
    message("");
    render();
    return true;
  } catch {
    message("Could not save progress. Check Chrome storage.");
    return false;
  } finally { saving=false; }
}
function report(card, i, site) {
  const box = el(card,"details","");
  el(box,"summary","Report problem");
  const reason = select(box,"Problem",reasons);
  button(box,"Keep private · Needs attention",()=>save(i,{status:"Needs attention",reason:reason.value},true));
  if (!site?.domain || webHost(site.url)!==site.domain || site.domain.split(".").length!==2) return;
  const preview = el(box,"p","");
  (reason.onchange = () => {
    preview.textContent = "Public GitHub draft · " + site.domain + " · " + reason.value + " · v" + version +
      ". Opening sends these details to GitHub. Submitting there links your profile to this site. Only share public domains.";
  })();
  button(box,"Open public draft on GitHub",()=>open(issue(site.domain,reason.value,version)));
}
function choose(i) {
  choice = i.key;
  message("");
  render();
  window.scrollTo(0,0);
}
function entry(parent,i,fn) {
  const b = button(parent,i.title,fn);
  b.className="entry";
  el(b,"small",[ruleOf(siteOf(i)).name,status(i)==="Pending" ? "" : status(i),date(i.modified),"…"+i.id.slice(-6)].filter(Boolean).join(" · "));
  return b;
}
function draw(i, matches) {
  const card = $("card"), s = state(i), site = siteOf(i), rule = ruleOf(site);
  const step = status(i);
  const target = site && destination(site,rule);
  async function start(verify,actionButton) {
    if (pending) return;
    const url=verify ? rule.signInUrl || site.url : target;
    const adobe=rule.name==="adobe.com";
    if (verify || rule.status==="Assisted") {
      const pattern=adobe ? "https://*.adobe.com/*" : new URL(url).origin+"/*";
      if (!await chrome.permissions.request({origins:[pattern]}))
        return message("Site access declined. Rotation stopped.");
    }
    if (!card.contains(actionButton) || !items.includes(i) || records[i.key] && state(i)!==s) return;
    const [current]=await chrome.tabs.query({active:true,currentWindow:true});
    if (i.archived) {
      const originalHost=webHost(current?.url);
      if (!matchingSite(i,originalHost)) return message("Return to the matching site to rotate this login.");
      if (i.canActivate) message("Unarchiving this login in 1Password…");
      const response=await requestItem(i,i.canActivate ? "activate" : "check");
      const next=response?.failed ? response : response?.overview;
      if (!items.includes(i) || host!==originalHost || !card.contains(actionButton)) return;
      const [active]=await chrome.tabs.query({active:true,currentWindow:true});
      if (active?.id!==current.id || webHost(active.url)!==originalHost) return;
      if (next?.failed) {
        const reason=next.code==="authorization_timeout" ? "1Password authorization timed out." :
          next.failed==="cli_read" ? "Could not read the archived login." :
          "Could not verify the login. Check it in 1Password before retrying.";
        return message(reason+" Rotation stopped. Log reference "+next.attempt+".");
      }
      if (!next && i.canActivate) return message("Could not verify the restored login. Check the item in 1Password. No password change started.");
      if (!next) return message("No active login found. In 1Password for Windows, open Archive, select "+i.title+" (…"+i.id.slice(-6)+"), choose Restore Item, then retry.");
      if (next.id!==i.id || matchingSite(next,originalHost)?.url!==site.url || !Number.isFinite(Date.parse(next.modified)))
        return message("The saved login changed. Refresh the queue.");
      Object.assign(i,next,{archived:false,canActivate:false});
      message("");
    }
    const tab=!verify && current?.url===url && current.id!=null ? current : await open(url);
    if (!items.includes(i)) return;
    const status=verify ? "Awaiting verification" : "In progress";
    if (!verify && rule.status!=="Assisted") return;
    if (!await save(i,{status,selectedOrigin:new URL(site.url).origin,selectedUrl:null,reason:"",observed:verify,started:true})) return;
    if (verify) verifyLogin(tab.id,i,new URL(url).origin);
    else if (rule.status==="Assisted") watchChange(tab.id,i,rule);
    render();
  }
  if (matches.includes(i)) el(card,"small","This site · "+host);
  el(card,"h1",i.title);
  if (!site) el(card,"strong","No website saved");
  else if (!matches.includes(i)) el(card,"strong",webHost(site.url));
  el(card,"p","Modified "+date(i.modified)+(s.verified ? " · Verified "+date(s.verified) : ""));
  if (i.archived) el(card,"p",i.canActivate
    ? "Unarchiving with the CLI can erase the username, notes and other fields."
    : "This login is archived. Restore it in 1Password for Windows, then check again.");
  if (rule.note) el(card,"p",rule.note);
  if (s.reason) el(card,"p",s.reason);
  const peers = items.filter(j=>j!==i && related(i,j));
  if (peers.length && !ongoing(i)) {
    const review = el(card,"details","");
    el(review,"summary","Review related logins ("+peers.length+")");
    el(review,"p","Current item …"+i.id.slice(-6)+". Compare in 1Password before grouping. Only the queue changes.");
    for (const peer of peers) {
      entry(review,peer,()=>choose(peer));
      if (!ongoing(i) && !ongoing(peer) && !["Duplicate","Verified"].includes(step) && status(peer)!=="Duplicate")
        button(review,"Hide current as duplicate of …"+peer.id.slice(-6),()=>save(i,{status:"Duplicate",duplicateOf:peer.key,reason:"Grouped with …"+peer.id.slice(-6)},true));
    }
  }
  if (step==="Duplicate") {
    button(card,"Restore to queue",()=>save(i,{status:"Pending",duplicateOf:null,reason:""}),true);
    return;
  }
  const options=document.createElement("details");
  el(options,"summary","More options");
  if (!site) {
    el(card,"p","Add a website in 1Password to change this password.");
  } else if (watch?.item===i) {
    if (watch.token) {
      if (rule.name==="reddit.com") el(card,"p","Password changed and saved in 1Password. Watching for a fresh sign-in to verify it.");
      else el(card,"p",(s.observed ? "Site reported success. " : "")+
        "Sign out and sign back in using the new password. Watching for a fresh sign-in…");
    } else {
      el(card,"p","Checking password settings…").id="hint";
    }
  } else {
    const verify=step==="Awaiting verification" && s.observed;
    const assisted=rule.status==="Assisted";
    const title=i.archived ? (i.canActivate ? "Unarchive and change password" : "Check again") : verify ? "Test sign-in ↗" : !assisted ? "Open site ↗" : step==="In progress" && s.started ? "Reopen settings" : "Change password";
    if (verify) el(card,"p","After saving on the site and in 1Password, sign out to test the new password.");
    if (!assisted) el(card,"p","Manual change only. This site has no automatic verification.");
    else if (!i.archived && step==="In progress" && s.started && !verify) el(card,"p","Check the site and 1Password before trying again.");
    const action=button(card,title,async()=>{
      if (pending || action.disabled || watch?.staged) return;
      action.disabled=true;
      action.textContent=i.archived ? "Checking 1Password…" : "Opening…";
      message("");
      try { await start(verify,action); }
      catch { message("Could not start. Check the connection and site permissions."); }
      finally {
        action.disabled=false;
        action.textContent=title;
      }
    },true);
  }
  if (watch?.locked) return;
  if (ongoing(i)) button(options,"Cancel rotation",()=>{stopWatch();save(i,{status:"Pending",reason:""});});
  card.append(options);
  button(options,"Skip this login",()=>save(i,{status:"Skipped",reason:""},true));
  report(options,i,site);
}

function render() {
  if (!port || $("queue").hidden) return;
  const visible=order(items,$("sort").value,host);
  const active=visible.filter(i=>["Pending","In progress","Awaiting verification"].includes(status(i)));
  const verified=visible.filter(i=>status(i)==="Verified").length;
  const total=visible.filter(i=>status(i)!=="Duplicate").length;
  $("count").textContent=verified+" / "+total+" verified · "+active.length+" remaining";
  $("meter").max=total||1;
  $("meter").value=verified;
  const query=$("search").value.toLowerCase(), filter=$("filter").value;
  const rows=(filter==="Active"?active:visible).filter(i=>
    [i.title,...i.sites.map(x=>webHost(x.url))].some(t=>t.toLowerCase().includes(query)) &&
    (filter==="All" || filter==="Active" || status(i)===filter)
  );
  const matches=rows.filter(i=>matchingSite(i,host));
  const chosen=watch?.locked ? watch.item : rows.find(i=>i.key===choice) || rows[0];
  if (watch && (watch.item!==chosen || !ongoing(chosen))) stopWatch();
  const card=$("card");
  card.replaceChildren();
  if (chosen) draw(chosen,matches);
  else el(card,"p",items.length ? "No matching logins in this view." : "No active logins in this account.");
  $("list").replaceChildren();
  for (const i of rows) {
    const b=entry($("list"),i,()=>{ if (chosen!==i) choose(i); });
    b.setAttribute("aria-current",String(i===chosen));
    b.disabled=i===chosen;
    if (matches.includes(i)) el(b,"small","This site");
  }
}
for (const id of ["sort","filter","search"]) $(id).oninput=()=>{
  choice=null;
  if (id==="sort") chrome.storage.local.set({[scope+":sort"]:$("sort").value});
  render();
};
connect();
