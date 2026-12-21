import { ConnectionState } from "./contracts.js?v=neon1";

const QUICK_PROMPTS = [
  { glyph: "chart", title: "حلّل بياناتي", text: "حلّل البيانات المرفقة وحدّد أهم الاتجاهات والقيم غير المعتادة." },
  { glyph: "list", title: "ضع خطة", text: "ضع لي خطة عملية مرتبة حسب الأولوية لتحقيق الهدف التالي: " },
  { glyph: "code", title: "راجع الكود", text: "راجع الكود التالي واشرح الأخطاء واقترح طريقة لاختبار الإصلاح: " },
  { glyph: "edit", title: "اكتب رسالة", text: "اكتب رسالة مهنية مختصرة حول الموضوع التالي: " },
];

/** Presentation layer. It knows DOM only and delegates every use case. */
export class FriendlyChatView {
  #host;
  #service;
  #root;
  #elements = {};
  #unsubscribe = null;
  #latestAssistantId = null;
  #voiceEnabled = false;
  #recognition = null;
  #rows = new Map();
  #file = null;
  #ready = false;
  #uploading = false;
  #catalog = null;
  #matches = [];
  #lookup = 0;
  #active = 0;
  #selected = null;

  constructor({ host, service }) {
    this.#host = host;
    this.#service = service;
    this.#root = document.createElement("section");
    this.#root.lang = "ar";
    this.#root.id = "hermes-friendly-chat";
    this.#root.setAttribute("dir", "rtl");
    this.#root.innerHTML = template();
  }

  mount() {
    const wrapper = this.#host.parentElement;
    if (!wrapper) throw new Error("لم يتم العثور على حاوية محادثة Hermes");

    wrapper.prepend(this.#root);
    wrapper.classList.add("friendly-chat-active");
    this.#cacheElements();
    this.#bindActions(wrapper);
    this.#unsubscribe = this.#service.subscribe((state) => this.render(state));
  }

  dispose() {
    this.#lookup++;
    this.#unsubscribe?.();
    this.#cancelMic();
    if (this.#voiceEnabled) window.speechSynthesis?.cancel();
    this.#root.remove();
  }

  render(state) {
    const status = connectionPresentation(state.connection);
    const conversationTitle = getConversationTitle(state.messages);
    const hasMessages = state.messages.length > 0;

    this.#root.dataset.hasMessages = String(hasMessages);
    const ui = this.#elements;
    ui.statusText.textContent = status.text;
    ui.statusDot.dataset.state = status.state;
    const online = state.connection === ConnectionState.OPEN;
    const disconnected = [ConnectionState.CLOSED, ConnectionState.ERROR].includes(state.connection);
    ui.activity.textContent = state.activity || "";
    ui.error.hidden = !state.error && !disconnected;
    ui.errorText.textContent = state.error || (disconnected ? status.text : "");
    ui.reconnect.hidden = !disconnected && (online || !state.error);
    this.#ready = online && !!state.sessionId && !state.busy;
    ui.stop.hidden = !state.busy || !state.sessionId || this.#uploading;
    ui.send.hidden = !ui.stop.hidden;
    ui.newChat.disabled = !online || state.busy || this.#uploading;
    ui.suggestions.hidden = ui.greeting.hidden = hasMessages;
    ui.messages.hidden = !hasMessages;
    ui.conversationTitle.textContent = hasMessages ? conversationTitle : "";
    this.#updateSend();
    this.#renderMessages(state.messages);

    const lastAssistant = [...state.messages].reverse().find((item) => item.role === "assistant");
    if (
      this.#voiceEnabled &&
      lastAssistant &&
      !lastAssistant.streaming &&
      lastAssistant.content &&
      lastAssistant.id !== this.#latestAssistantId
    ) {
      this.#latestAssistantId = lastAssistant.id;
      speakArabic(lastAssistant.content);
    }
  }

  #cacheElements() {
    const byRole = (role) => this.#root.querySelector(`[data-role="${role}"]`);
    this.#elements = {
      returnButton: byRole("return-simple"),
      greeting: byRole("greeting"),
      messages: byRole("messages"),
      file: byRole("file"),
      attach: byRole("attach"),
      fileChip: byRole("file-chip"),
      filename: byRole("filename"),
      remove: byRole("remove"),
      suggestions: byRole("suggestions"),
      composer: byRole("composer"),
      picker: byRole("skill-picker"),
      count: byRole("skill-count"),
      options: byRole("skill-options"),
      skills: byRole("skills"),
      dismiss: byRole("dismiss"),
      send: byRole("send"),
      stop: byRole("stop"),
      newChat: byRole("new-chat"),
      advanced: byRole("advanced"),
      mic: byRole("mic"),
      voice: byRole("voice"),
      activity: byRole("activity"),
      statusText: byRole("status-text"),
      statusDot: byRole("status-dot"),
      error: byRole("error"),
      errorText: byRole("error-text"),
      reconnect: byRole("reconnect"),
      conversationTitle: byRole("conversation-title"),
    };
  }

  #updateSend() {
    const ui = this.#elements;
    ui.send.disabled = !this.#ready || this.#uploading || !ui.composer.value.trim() || !ui.picker.hidden || ui.composer.value.trim() === "/";
    ui.attach.disabled = ui.remove.disabled = ui.mic.disabled = this.#uploading;
  }

  #selectFile(file) {
    this.#file = file;
    this.#elements.fileChip.hidden = !file;
    this.#elements.filename.textContent = file?.name || "";
    this.#elements.file.value = "";
  }

  #closeSkills() {
    const ui = this.#elements;
    this.#lookup++;
    ui.picker.hidden = true;
    this.#root.removeAttribute("data-picking");
    ui.composer.removeAttribute("aria-activedescendant");
    ui.skills.setAttribute("aria-expanded", "false");
    this.#matches = [];
    this.#updateSend();
  }

  #highlight(index) {
    const ui = this.#elements;
    const options = ui.options.children;
    if (!options.length) return;
    options[this.#active]?.setAttribute("aria-selected", "false");
    this.#active = (index + options.length) % options.length;
    const option = options[this.#active];
    option.setAttribute("aria-selected", "true");
    ui.composer.setAttribute("aria-activedescendant", option.id);
    option.scrollIntoView({ block: "nearest" });
  }

  async #showSkills(query) {
    const ui = this.#elements;
    const id = ++this.#lookup;
    ui.picker.hidden = false;
    this.#root.dataset.picking = "true";
    ui.skills.setAttribute("aria-expanded", "true");
    ui.composer.removeAttribute("aria-activedescendant");
    ui.options.replaceChildren();
    this.#matches = [];
    this.#updateSend();
    ui.count.textContent = "جارٍ تحميل المهارات…";
    try {
      this.#catalog ??= this.#service.listSkills();
      const skills = await this.#catalog;
      if (id !== this.#lookup) return;
      const term = query.toLowerCase();
      const prefix = (s) => s.command.slice(1).toLowerCase().startsWith(term);
      this.#matches = skills.filter((s) =>
        s.command.toLowerCase().includes(term) || s.description.toLowerCase().includes(term)
      ).sort((a, b) => Number(prefix(b)) - Number(prefix(a)));
      const count = this.#matches.length;
      ui.count.textContent = count ? "المهارات · " + count
        : skills.length ? "لا توجد مهارة مطابقة" : "لا توجد مهارات مفعّلة";
      const rows = document.createDocumentFragment();
      this.#matches.forEach(({ command, description }, index) => {
        const row = document.createElement("div");
        row.setAttribute("role", "option");
        row.id = "hf-skill-" + index;
        row.dataset.index = index;
        row.setAttribute("aria-selected", "false");
        const name = document.createElement("strong");
        name.dir = "ltr";
        name.textContent = command;
        const info = document.createElement("span");
        info.dir = "auto";
        info.textContent = description;
        row.title = description;
        row.append(name, info);
        rows.append(row);
      });
      ui.options.append(rows);
      ui.options.scrollTop = 0;
      this.#highlight(0);
    } catch {
      if (id !== this.#lookup) return;
      this.#catalog = null;
      ui.count.textContent = "تعذّر تحميل المهارات. أعد فتح القائمة للمحاولة.";
    }
  }

  #pick(index) {
    const ui = this.#elements;
    const item = this.#matches[index];
    if (!item) return;
    const draft = this.#selected
      ? ui.composer.value.slice(this.#selected.length).trimStart()
      : ui.composer.value.replace(/^\/[^\s/]*$/u, "");
    const value = item.command + " " + draft;
    if (value.length > ui.composer.maxLength) {
      ui.count.textContent = "اختصر الرسالة قبل إضافة المهارة";
      return;
    }
    this.#selected = item.command;
    ui.composer.value = value;
    this.#closeSkills();
    resizeComposer(ui.composer);
    ui.composer.focus();
    ui.composer.setSelectionRange(value.length, value.length);
  }

  #bindActions(wrapper) {
    const ui = this.#elements;
    const focusComposer = () => ui.composer.focus();
    const startNewConversation = async () => {
      this.#cancelMic();
      this.#selectFile(null);
      ui.composer.value = "";
      this.#selected = this.#catalog = null;
      this.#closeSkills();
      resizeComposer(ui.composer);
      await this.#service.newConversation();
      focusComposer();
    };

    const sendCurrent = async () => {
      if (ui.send.disabled || ui.send.hidden) return;
      this.#cancelMic();
      const text = ui.composer.value;
      this.#uploading = Boolean(this.#file || this.#selected);
      this.#updateSend();
      try {
        if (!(await this.#service.send(text, this.#file, this.#selected))) return;
        if (ui.composer.value === text) {
          ui.composer.value = "";
          this.#selected = null;
        }
        this.#selectFile(null);
        resizeComposer(ui.composer);
        focusComposer();
      } finally {
        this.#uploading = false;
        this.render(this.#service.snapshot);
      }
    };

    ui.attach.addEventListener("click", () => {
      // Prefer the installed Hermes attachment extension when present.
      const external = document.querySelector(".hermes-attachment-bar .hermes-attachment-button");
      (external || ui.file).click();
    });
    ui.file.addEventListener("change", () => {
      const file = ui.file.files[0];
      if (!file) return;
      if (!file.size || file.size > 8 * 1024 * 1024) {
        ui.file.value = "";
        ui.error.hidden = false;
        ui.errorText.textContent = "اختر ملفًا غير فارغ بحجم لا يتجاوز ٨ ميغابايت.";
        return;
      }
      this.#selectFile(file);
      this.render(this.#service.snapshot);
      focusComposer();
    });
    ui.remove.addEventListener("click", () => this.#selectFile(null));
    ui.send.addEventListener("click", sendCurrent);
    const dismiss = () => {
      if (ui.composer.value === "/") ui.composer.value = "";
      this.#closeSkills();
      focusComposer();
    };
    ui.dismiss.addEventListener("click", dismiss);
    ui.skills.addEventListener("click", () => {
      this.#cancelMic();
      if (!ui.picker.hidden) return dismiss();
      if (!ui.composer.value) ui.composer.value = "/";
      this.#catalog = null;
      focusComposer();
      void this.#showSkills("");
    });
    ui.options.addEventListener("mousedown", (event) => event.preventDefault());
    ui.options.addEventListener("click", (event) => {
      const row = event.target.closest("[data-index]");
      if (row) this.#pick(Number(row.dataset.index));
    });
    this.#root.addEventListener("pointerdown", (event) => {
      if (!ui.picker.hidden && !event.target.closest(".hf-picker, textarea, [data-role=skills]")) {
        this.#closeSkills();
      }
    });
    ui.composer.addEventListener("input", (event) => {
      if (event.isTrusted) this.#cancelMic();
      const value = ui.composer.value;
      if (this.#selected && value.split(/\s/u)[0] !== this.#selected) this.#selected = null;
      if (/^\/[^\s/]*$/u.test(value)) {
        if (ui.picker.hidden) this.#catalog = null;
        void this.#showSkills(value.slice(1));
      } else if (!ui.picker.hidden) {
        this.#closeSkills();
      }
      resizeComposer(ui.composer);
      this.#updateSend();
    });
    ui.composer.addEventListener("keydown", (event) => {
      if (event.isComposing) return;
      if (!ui.picker.hidden && !event.shiftKey) {
        if (event.key === "Escape") {
          event.preventDefault();
          return dismiss();
        }
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          return this.#highlight(this.#active + (event.key === "ArrowDown" ? 1 : -1));
        }
        if (event.key === "Enter" || (event.key === "Tab" && this.#matches.length)) {
          event.preventDefault();
          return this.#pick(this.#active);
        }
      }
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        void sendCurrent();
      }
    });

    ui.newChat.addEventListener("click", startNewConversation);
    this.#elements.stop.addEventListener("click", () => this.#service.interrupt());
    this.#elements.reconnect.addEventListener("click", () => this.#service.reconnect());
    ui.messages.addEventListener("click", async (event) => {
      const button = event.target.closest("[data-copy]");
      if (!button) return;
      const item = this.#service.snapshot.messages.find((entry) => entry.id === button.dataset.copy);
      if (!item) return;
      try {
        await navigator.clipboard.writeText(item.content);
        button.innerHTML = icon("check");
        window.setTimeout(() => { button.innerHTML = icon("copy"); }, 1500);
      } catch {
        ui.error.hidden = false;
        ui.errorText.textContent = "تعذّر النسخ التلقائي. حدّد النص وانسخه يدويًا.";
      }
    });

    this.#elements.advanced.addEventListener("click", () => {
      this.#cancelMic();
      this.#closeSkills();
      wrapper.classList.remove("friendly-chat-active");
      wrapper.classList.add("friendly-chat-advanced");
      this.#root.dataset.mode = "advanced";
    });
    this.#elements.returnButton.addEventListener("click", () => {
      wrapper.classList.remove("friendly-chat-advanced");
      wrapper.classList.add("friendly-chat-active");
      this.#root.dataset.mode = "simple";
      focusComposer();
    });

    this.#elements.voice.addEventListener("click", () => {
      this.#voiceEnabled = !this.#voiceEnabled;
      this.#elements.voice.dataset.enabled = String(this.#voiceEnabled);
      this.#elements.voice.setAttribute("aria-pressed", String(this.#voiceEnabled));
      this.#elements.voice.title = this.#voiceEnabled
        ? "إيقاف قراءة الردود"
        : "قراءة الردود صوتيًا";
      if (!this.#voiceEnabled) window.speechSynthesis?.cancel?.();
    });

    this.#elements.mic.addEventListener("click", () => this.#toggleMicrophone());

    for (const button of this.#root.querySelectorAll("[data-prompt]")) {
      button.addEventListener("click", () => {
        this.#cancelMic();
        const { selectionStart, selectionEnd, value, maxLength } = ui.composer;
        const room = maxLength - value.length + selectionEnd - selectionStart;
        ui.composer.setRangeText((button.dataset.prompt || "").slice(0, room), selectionStart, selectionEnd, "end");
        ui.composer.dispatchEvent(new Event("input"));
        focusComposer();
      });
    }
  }

  #renderMessages(messages) {
    const log = this.#elements.messages;
    const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 64;
    if (!messages.length) {
      this.#rows.clear();
      if (log.childElementCount) log.replaceChildren();
      return;
    }
    // Keep previous turns mounted while the last response streams.
    let added = false;
    for (const item of messages) {
      let row = this.#rows.get(item.id);
      if (row && row.dataset.done === "true") continue;
      if (!row) {
        row = document.createElement("article");
        row.className = "hf-message hf-" + item.role;
        row.setAttribute("aria-label", item.role === "user" ? "أنت" : item.role === "notice" ? "تنبيه" : "Hermes");
        this.#rows.set(item.id, row);
        log.append(row);
        added = true;
      }
      const body = renderText(item.content || (item.streaming ? "…" : ""));
      row.innerHTML = `<div dir="auto" class="hf-message-body">${body}</div>`;
      if (item.role === "assistant" && !item.streaming) {
        const copy = document.createElement("button");
        copy.type = "button";
        copy.dataset.copy = item.id;
        copy.setAttribute("aria-label", "نسخ الرد");
        copy.title = "نسخ الرد";
        copy.innerHTML = icon("copy");
        row.append(copy);
      }
      row.dataset.done = String(!item.streaming);
    }
    if (follow || (added && messages.at(-1).role === "user")) log.scrollTop = log.scrollHeight;
  }

  #cancelMic() {
    const current = this.#recognition;
    this.#recognition = null;
    current?.abort();
    if (this.#elements.mic) this.#elements.mic.dataset.listening = "false";
  }

  #toggleMicrophone() {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      this.#elements.error.hidden = false;
      this.#elements.errorText.textContent =
        "التعرف الصوتي غير مدعوم في هذا المتصفح. استخدم Chrome أو Edge.";
      return;
    }

    if (this.#recognition) {
      this.#cancelMic();
      return;
    }

    const original = this.#elements.composer.value.trim();
    const recognition = new Recognition();
    this.#recognition = recognition;
    recognition.lang = "ar-SA";
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onstart = () => {
      if (this.#recognition === recognition) this.#elements.mic.dataset.listening = "true";
    };
    recognition.onresult = (event) => {
      if (this.#recognition !== recognition) return;
      const text = Array.from(event.results, (result) => result[0].transcript).join("");
      const input = this.#elements.composer;
      input.value = [original, text.trim()].filter(Boolean).join(" ").slice(0, input.maxLength);
      input.dispatchEvent(new Event("input"));
    };
    recognition.onerror = (event) => {
      if (this.#recognition !== recognition) return;
      this.#elements.error.hidden = false;
      this.#elements.errorText.textContent = `تعذر التعرف على الصوت: ${event.error || "خطأ غير معروف"}`;
    };
    recognition.onend = () => {
      if (this.#recognition !== recognition) return;
      this.#recognition = null;
      this.#elements.mic.dataset.listening = "false";
      this.#elements.composer.focus();
    };
    try {
      recognition.start();
    } catch {
      this.#cancelMic();
      this.#elements.error.hidden = false;
      this.#elements.errorText.textContent = "تعذر تشغيل الميكروفون. تحقق من إذن المتصفح.";
    }
  }
}

const paths = {
  add: "M12 5v14M5 12h14",
  mic: "M9 5a3 3 0 1 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1M12 18v4",
  send: "M12 20V4m-7 7 7-7 7 7",
  stop: "M6 6h12v12H6Z",
  voice: "M3 9h4l5-4v14l-5-4H3ZM16 9q3 3 0 6M19 5q7 7 0 14",
  terminal: "M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM7 9l3 3-3 3m6 0h4",
  edit: "M12 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7M17 4l3 3m-9 9-4 1 1-4L18 3a2.12 2.12 0 0 1 3 3Z",
  chart: "M4 19V9m6 10V4m6 15v-7m5 7H2",
  list: "m3 6 2 2 3-4m4 2h9M3 13l2 2 3-4m4 2h9M4 20h2m6 0h9",
  code: "m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
  close: "m6 6 12 12M6 18 18 6",
  copy: "M9 9h12v12H9zM5 15H3V3h12v2",
  check: "M4 12l5 5L20 6",
};

function icon(name) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true" width="20" height="20" fill="none"
    stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
    <path d="${paths[name]}"/></svg>`;
}

function template() {
  const prompts = QUICK_PROMPTS.map(
    ({ title, text, glyph }) => `
      <button type="button" class="hf-suggestion" data-prompt="${escapeAttribute(text)}">
        ${icon(glyph)}${escapeHtml(title)}
      </button>`,
  ).join("");

  return `
    <button type="button" class="hf-return" data-role="return-simple">العودة إلى المحادثة</button>
    <div class="hf-shell">
      <header class="hf-topbar">
        <strong dir="ltr">Hermes</strong>
        <span class="hf-connection" role="status">
          <span data-role="status-dot"></span><span data-role="status-text"></span>
        </span>
        <span data-role="conversation-title" dir="auto"></span>
        <button type="button" data-role="voice" aria-pressed="false" title="قراءة الردود صوتيًا" aria-label="قراءة الردود صوتيًا">${icon("voice")}</button>
        <button type="button" data-role="advanced" aria-label="الوضع المتقدم" title="الوضع المتقدم">${icon("terminal")}</button>
        <button type="button" class="hf-new-chat" data-role="new-chat" aria-label="محادثة جديدة" title="محادثة جديدة">
          ${icon("edit")}<span>محادثة جديدة</span>
        </button>
      </header>

      <div class="hf-stage">
        <h1 data-role="greeting"><span class="hf-star" aria-hidden="true"></span>من أين نبدأ؟</h1>
        <div class="hf-messages" data-role="messages" role="log" aria-label="المحادثة" hidden></div>
        <div class="hf-error" data-role="error" role="alert" hidden>
          <span data-role="error-text"></span>
          <button type="button" data-role="reconnect">إعادة الاتصال</button>
        </div>
        <section data-role="skill-picker" class="hf-picker" aria-label="اختيار المهارة" hidden>
          <header>
            <strong data-role="skill-count" role="status"></strong>
            <span>↑ ↓ للتنقل · Enter للاختيار</span>
            <button type="button" data-role="dismiss" aria-label="إغلاق المهارات">×</button>
          </header>
          <div id="hf-skills" data-role="skill-options" role="listbox" aria-label="المهارات"></div>
        </section>
        <div class="hf-composer">
          <div class="hf-file" data-role="file-chip" hidden>
            <bdi data-role="filename"></bdi>
            <button type="button" data-role="remove" aria-label="إزالة المرفق">${icon("close")}</button>
          </div>
          <textarea data-role="composer" aria-autocomplete="list" aria-controls="hf-skills" dir="auto" rows="1" maxlength="20000" placeholder="اسأل Hermes" aria-label="رسالتك إلى Hermes"></textarea>
          <div class="hf-actions">
            <input type="file" data-role="file" hidden>
            <button type="button" data-role="attach" title="إرفاق ملف" aria-label="إرفاق ملف">${icon("add")}</button>
            <button type="button" data-role="skills" aria-controls="hf-skills" aria-expanded="false" title="عرض المهارات (/)" aria-label="عرض المهارات"><kbd>/</kbd> المهارات</button>
            <span data-role="activity" role="status"></span>
            <button type="button" class="hf-mic" data-role="mic" aria-label="إملاء صوتي" title="إملاء صوتي" data-listening="false">${icon("mic")}</button>
            <button type="button" class="hf-stop" data-role="stop" hidden aria-label="إيقاف التنفيذ" title="إيقاف التنفيذ">${icon("stop")}</button>
            <button type="button" class="hf-send" data-role="send" aria-label="إرسال الرسالة" title="إرسال الرسالة">${icon("send")}</button>
          </div>
        </div>
        <div class="hf-suggestions" data-role="suggestions">${prompts}</div>
      </div>
    </div>`;
}

function connectionPresentation(state) {
  switch (state) {
    case ConnectionState.OPEN:
      return { state: "open", text: "متصل" };
    case ConnectionState.CONNECTING:
      return { state: "connecting", text: "جارٍ الاتصال" };
    case ConnectionState.ERROR:
      return { state: "error", text: "فشل الاتصال" };
    case ConnectionState.CLOSED:
      return { state: "closed", text: "غير متصل" };
    default:
      return { state: "idle", text: "قيد التجهيز" };
  }
}

function getConversationTitle(messages) {
  const firstUserMessage = messages.find((item) => item.role === "user" && item.content?.trim());
  if (!firstUserMessage) return "محادثة جديدة";
  const title = firstUserMessage.content.replace(/\s+/g, " ").trim();
  return title.length > 34 ? `${title.slice(0, 34)}…` : title;
}

function resizeComposer(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
}

function renderText(value) {
  return escapeHtml(String(value || ""))
    .replace(/```([\s\S]*?)```/g, "<pre><code>$1</code></pre>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\n/g, "<br>");
}

function containsArabic(value) {
  return /[\u0600-\u06FF]/.test(String(value || ""));
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttribute(value) {
  return escapeHtml(value).replaceAll("`", "&#096;");
}

function speakArabic(rawText) {
  if (!("speechSynthesis" in window)) return;
  const text = String(rawText || "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/[`*_>#\[\]()]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!text) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text.slice(0, 4000));
  utterance.lang = containsArabic(text) ? "ar-SA" : "en-US";
  utterance.rate = 1;
  window.speechSynthesis.speak(utterance);
}
