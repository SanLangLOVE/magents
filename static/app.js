function getOrCreateSessionId() {
  const key = "qa_bot_session_id";
  let v = localStorage.getItem(key);
  if (!v) {
    v = crypto.randomUUID();
    localStorage.setItem(key, v);
  }
  return v;
}

function setSessionId(v) {
  const key = "qa_bot_session_id";
  localStorage.setItem(key, v);
}

function el(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text != null) e.textContent = text;
  return e;
}

function fmtTime(iso) {
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const now = new Date();
    const sameDay = d.toDateString() === now.toDateString();
    return sameDay
      ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : d.toLocaleDateString([], { month: "2-digit", day: "2-digit" });
  } catch (_e) {
    return "";
  }
}

function ensureShell() {
  // If the HTML shell is minimal (server-generated), create the whole UI here.
  if (document.querySelector(".app")) return;

  document.body.innerHTML = "";

  const app = el("div", "app");

  const sidebar = el("aside", "sidebar");
  const sbHeader = el("div", "sidebar__header");
  const sbTitleWrap = el("div", "");
  sbTitleWrap.appendChild(el("div", "sidebar__title", "历史对话"));
  sbTitleWrap.appendChild(el("div", "sidebar__sub", "SQLite 持久化"));
  const sbActions = el("div", "sidebar__actions");
  const newBtn = el("button", "btn btn--secondary", "新对话");
  newBtn.id = "newChatBtn";
  newBtn.type = "button";
  sbActions.appendChild(newBtn);
  sbHeader.appendChild(sbTitleWrap);
  sbHeader.appendChild(sbActions);

  const sbSearch = el("div", "sidebar__search");
  const searchInput = el("input", "");
  searchInput.id = "convSearch";
  searchInput.type = "text";
  searchInput.placeholder = "搜索标题…";
  sbSearch.appendChild(searchInput);

  const convList = el("div", "convList");
  convList.id = "convList";

  sidebar.appendChild(sbHeader);
  sidebar.appendChild(sbSearch);
  sidebar.appendChild(convList);

  const topbar = el("header", "topbar");
  const title = el("div", "title");
  title.appendChild(el("div", "title__name", "智能问答机器人"));
  title.appendChild(el("div", "title__sub", "多 Agent（Router）· SSE 流式"));

  const actions = el("div", "actions");
  const summaryBtn = el("button", "btn btn--secondary", "总结");
  summaryBtn.id = "summaryBtn";
  summaryBtn.type = "button";
  const clearBtn = el("button", "btn btn--secondary", "清空对话");
  clearBtn.id = "clearBtn";
  clearBtn.type = "button";
  actions.appendChild(summaryBtn);
  actions.appendChild(clearBtn);

  topbar.appendChild(title);
  topbar.appendChild(actions);

  const suggestions = el("div", "suggestions");
  suggestions.id = "suggestions";

  const chat = el("main", "chat");
  chat.id = "chat";
  chat.setAttribute("aria-live", "polite");

  const composer = el("footer", "composer");
  const input = el("textarea", "composer__input");
  input.id = "input";
  input.placeholder = "输入问题…（Enter 发送，Shift+Enter 换行）";
  input.autocomplete = "off";
  input.rows = 1;
  input.spellcheck = false;

  const sendBtn = el("button", "btn", "发送");
  sendBtn.id = "sendBtn";
  sendBtn.type = "button";

  composer.appendChild(input);
  composer.appendChild(sendBtn);

  app.appendChild(sidebar);
  app.appendChild(topbar);
  app.appendChild(suggestions);
  app.appendChild(chat);
  app.appendChild(composer);

  document.body.appendChild(app);
}

function _avatarText(role) {
  return role === "user" ? "你" : "AI";
}

function appendMessage({ role, text, meta }) {
  const chat = document.getElementById("chat");
  const row = el("div", `row row--${role}`);
  const avatar = el("div", `avatar avatar--${role}`, _avatarText(role));
  const bubble = el("div", `bubble bubble--${role}`, text);
  if (role === "assistant") {
    row.appendChild(avatar);
    row.appendChild(bubble);
  } else {
    row.appendChild(bubble);
    row.appendChild(avatar);
  }
  if (meta) {
    const m = el("div", "meta", meta);
    bubble.appendChild(m);
  }
  chat.appendChild(row);
  chat.scrollTop = chat.scrollHeight;
}

function setSending(sending) {
  const btn = document.getElementById("sendBtn");
  const input = document.getElementById("input");
  btn.disabled = sending;
  input.disabled = sending;
}

function appendStreamingAssistantBubble() {
  const chat = document.getElementById("chat");
  const row = el("div", "row row--assistant");
  const avatar = el("div", "avatar avatar--assistant", _avatarText("assistant"));
  const bubble = el("div", "bubble bubble--assistant");
  // Ensure a text node exists as the first child, so we can stream-update it.
  bubble.appendChild(document.createTextNode(""));
  const meta = el("div", "meta", "");
  bubble.appendChild(meta);
  row.appendChild(avatar);
  row.appendChild(bubble);
  chat.appendChild(row);
  chat.scrollTop = chat.scrollHeight;
  return { bubble, meta };
}

function autosizeTextarea(t) {
  if (!t) return;
  t.style.height = "0px";
  const max = 140;
  t.style.height = Math.min(max, t.scrollHeight) + "px";
}

function clearChatUI() {
  const chat = document.getElementById("chat");
  chat.innerHTML = "";
}

async function fetchJSON(url) {
  const r = await fetch(url, { headers: { "cache-control": "no-store" } });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return await r.json();
}

async function postJSON(url, bodyObj) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json", "cache-control": "no-store" },
    body: JSON.stringify(bodyObj || {}),
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return await r.json();
}

async function loadConversationList(filterText = "") {
  const listEl = document.getElementById("convList");
  const sid = getOrCreateSessionId();
  const data = await fetchJSON("/api/conversations?limit=80");
  const items = data.items || [];
  const q = (filterText || "").trim().toLowerCase();
  const filtered = q ? items.filter((c) => String(c.title || "").toLowerCase().includes(q)) : items;

  listEl.innerHTML = "";
  if (!filtered.length) {
    const empty = el("div", "meta", "暂无历史对话");
    empty.style.padding = "10px 12px";
    listEl.appendChild(empty);
    return;
  }
  for (const c of filtered) {
    const b = el("button", `convItem${c.session_id === sid ? " convItem--active" : ""}`, "");
    b.type = "button";
    const t = el("div", "convItem__title", c.title || "新对话");
    const m = el("div", "convItem__meta", fmtTime(c.updated_at || c.created_at || ""));
    b.appendChild(t);
    b.appendChild(m);
    b.addEventListener("click", async () => {
      await openConversation(String(c.session_id));
    });
    listEl.appendChild(b);
  }
}

async function openConversation(session_id) {
  setSessionId(session_id);
  const data = await fetchJSON(`/api/conversations/${encodeURIComponent(session_id)}?limit=800`);
  clearChatUI();
  for (const msg of data.messages || []) {
    const role = msg.role === "assistant" ? "assistant" : "user";
    appendMessage({ role, text: msg.content || "", meta: msg.agent ? `agent: ${msg.agent}` : undefined });
  }
  await loadConversationList(document.getElementById("convSearch").value || "");
}

async function sendMessage(message) {
  const session_id = getOrCreateSessionId();
  setSending(true);
  try {
    const { bubble, meta } = appendStreamingAssistantBubble();
    let acc = "";
    let finished = false;
    let outcome = "running"; // "running" | "ok" | "err"
    let startedAt = performance.now();

    const url =
      "/api/chat/stream?session_id=" +
      encodeURIComponent(session_id) +
      "&message=" +
      encodeURIComponent(message);

    const es = new EventSource(url);

    await new Promise((resolve, reject) => {
      const statuses = [];
      const statusCounts = new Map();

      const renderMeta = () => {
        const stage = statuses.length
          ? statuses
              .map((s) => {
                const c = statusCounts.get(s) || 1;
                return c > 1 ? `${s}×${c}` : s;
              })
              .join(" → ")
          : "connecting";
        const agent = meta.dataset.agent || "";
        const elapsed =
          meta.dataset.elapsedMs != null ? `${meta.dataset.elapsedMs}ms` : `${Math.round(performance.now() - startedAt)}ms`;
        const badge = outcome === "ok" ? "done" : outcome === "err" ? "failed" : "running";
        meta.innerHTML = "";

        const pill = el(
          "span",
          `meta__pill ${
            outcome === "ok" ? "meta__pill--ok" : outcome === "err" ? "meta__pill--err" : "meta__pill--run"
          }`,
          ""
        );
        pill.appendChild(
          el(
            "span",
            `meta__icon ${
              outcome === "ok" ? "meta__icon--ok" : outcome === "err" ? "meta__icon--err" : "meta__icon--run"
            }`,
            ""
          )
        );
        pill.appendChild(el("span", "", badge));
        meta.appendChild(pill);

        const stagePill = el("span", "meta__pill", "");
        stagePill.appendChild(el("span", "meta__dot", ""));
        stagePill.appendChild(el("span", "", stage));
        meta.appendChild(stagePill);

        if (agent) {
          const agentPill = el("span", "meta__pill", "");
          agentPill.appendChild(el("span", "meta__dot", ""));
          agentPill.appendChild(el("span", "", `agent: ${agent}`));
          meta.appendChild(agentPill);
        }

        const timePill = el("span", "meta__pill", "");
        timePill.appendChild(el("span", "meta__dot", ""));
        timePill.appendChild(el("span", "", elapsed));
        meta.appendChild(timePill);
      };

      renderMeta();

      es.addEventListener("status", (ev) => {
        try {
          const obj = JSON.parse(ev.data || "{}");
          if (obj.stage) {
            const stage = String(obj.stage);
            const prev = statuses.length ? statuses[statuses.length - 1] : null;
            // Collapse repeats: keep one stage + count.
            if (prev === stage) {
              statusCounts.set(stage, (statusCounts.get(stage) || 1) + 1);
            } else {
              statuses.push(stage);
              statusCounts.set(stage, 1);
            }
          }
          if (obj.agent) meta.dataset.agent = obj.agent;
          if (obj.elapsed_ms != null) meta.dataset.elapsedMs = String(obj.elapsed_ms);
          renderMeta();
        } catch (_e) {
          // ignore
        }
      });

      es.addEventListener("delta", (ev) => {
        try {
          const obj = JSON.parse(ev.data || "{}");
          const t = obj.text ?? "";
          acc += t;
          bubble.childNodes[0].nodeValue = acc;
        } catch (_e) {
          // ignore bad chunks
        }
      });

      es.addEventListener("done", (ev) => {
        finished = true;
        outcome = "ok";
        try {
          const obj = JSON.parse(ev.data || "{}");
          if (obj.agent) meta.dataset.agent = obj.agent;
          if (obj.elapsed_ms != null) meta.dataset.elapsedMs = String(obj.elapsed_ms);
          renderMeta();
        } catch (_e) {
          renderMeta();
        }
        es.close();
        resolve();
      });

      es.addEventListener("stream_error", (ev) => {
        finished = true;
        outcome = "err";
        try {
          const obj = JSON.parse(ev.data || "{}");
          bubble.childNodes[0].nodeValue =
            "请求失败：" + (obj.message != null ? String(obj.message) : "服务器错误");
        } catch (_e) {
          bubble.childNodes[0].nodeValue = "请求失败：服务器错误";
        }
        meta.dataset.agent = meta.dataset.agent || "router";
        renderMeta();
        es.close();
        resolve();
      });

      es.addEventListener("error", (_ev) => {
        es.close();
        // Some browsers dispatch an 'error' when the server closes the stream
        // (even after we already got data/done). Treat it as success if we
        // already have content or finished normally.
        if (finished || acc) {
          resolve();
          return;
        }
        outcome = "err";
        bubble.childNodes[0].nodeValue = "请求失败：SSE 连接异常";
        reject(new Error("SSE error"));
      });
    });
  } catch (e) {
    appendMessage({ role: "assistant", text: `请求失败：${e.message}` });
  } finally {
    setSending(false);
  }
}

function boot() {
  ensureShell();
  const input = document.getElementById("input");
  const sendBtn = document.getElementById("sendBtn");
  const clearBtn = document.getElementById("clearBtn");
  const summaryBtn = document.getElementById("summaryBtn");
  const suggestions = document.getElementById("suggestions");
  const newChatBtn = document.getElementById("newChatBtn");
  const convSearch = document.getElementById("convSearch");

  const defaultChips = ["北京天气怎么样", "今天科技新闻", "我的订单", "我要退票", "重新预定 A12345"];
  suggestions.innerHTML = "";
  for (const t of defaultChips) {
    const b = el("button", "chip", t);
    b.type = "button";
    b.addEventListener("click", () => {
      input.value = t;
      autosizeTextarea(input);
      input.focus();
    });
    suggestions.appendChild(b);
  }

  loadConversationList().catch(() => {});

  appendMessage({
    role: "assistant",
    text:
      "你好！我可以：\n- 查询天气（中国天气网，失败会提示原因）\n- 查询新闻（RSS，多源抓取，失败会提示原因）\n- 办理退票（SQLite 订单 + 退票记录）\n\n试试问：北京天气怎么样？",
    meta: "agent: router",
  });

  const doSend = async () => {
    const msg = input.value.trim();
    if (!msg) return;
    input.value = "";
    autosizeTextarea(input);
    appendMessage({ role: "user", text: msg });
    await sendMessage(msg);
    loadConversationList(convSearch.value || "").catch(() => {});
  };

  sendBtn.addEventListener("click", doSend);
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      doSend();
    }
  });
  input.addEventListener("input", () => autosizeTextarea(input));
  autosizeTextarea(input);

  convSearch.addEventListener("input", () => {
    loadConversationList(convSearch.value || "").catch(() => {});
  });

  newChatBtn.addEventListener("click", async () => {
    const sid = crypto.randomUUID();
    setSessionId(sid);
    clearChatUI();
    appendMessage({
      role: "assistant",
      text: "已开启新对话。你可以直接提问。",
      meta: "agent: router",
    });
    await loadConversationList(convSearch.value || "");
    input.focus();
  });

  summaryBtn.addEventListener("click", async () => {
    const sid = getOrCreateSessionId();
    appendMessage({ role: "assistant", text: "正在生成本对话总结…", meta: "agent: summary" });
    try {
      const data = await postJSON(`/api/conversations/${encodeURIComponent(sid)}/summary`, {});
      appendMessage({ role: "assistant", text: data.summary || "（总结为空）", meta: `agent: summary | via: ${data.via || "fallback"}` });
      await loadConversationList(convSearch.value || "");
    } catch (e) {
      appendMessage({ role: "assistant", text: `总结失败：${e.message}`, meta: "agent: summary" });
    }
  });

  clearBtn.addEventListener("click", () => {
    clearChatUI();
  });
}

boot();

