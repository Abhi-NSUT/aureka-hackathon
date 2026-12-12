/*! AU Saathi widget v1.0.0 | framework-free web component, Shadow DOM, no dependencies.
 *
 * Script tag:
 *   <script src="https://HOST/widget/v1/widget.js" data-key="pk_demo_123" defer></script>
 *   Optional: data-api, data-lang (auto|en|hi|hinglish), data-theme (#hex), data-accent (#hex),
 *             data-position (bottom-right|bottom-left), data-title, data-greeting, data-mode (chat|search-bar)
 *
 * Element (npm / manual):
 *   <saathi-chat api-key="pk_demo_123" api="https://HOST" mode="search-bar"></saathi-chat>
 */
(function () {
  "use strict";
  if (window.customElements && customElements.get("saathi-chat")) return;

  var script = document.currentScript;
  var scriptCfg = {};
  if (script && script.dataset) {
    scriptCfg = Object.assign({}, script.dataset);
    if (!scriptCfg.api) {
      try { scriptCfg.api = new URL(script.src).origin; } catch (e) { scriptCfg.api = ""; }
    }
  }

  var STR = {
    en: { title: "AU Saathi", placeholder: "Ask a question…", send: "Send",
          open: "Open assistant", close: "Close assistant", mic: "Speak your question", listening: "Listening…",
          sources: "Sources", helpful: "Helpful", notHelpful: "Not helpful", thanks: "Thanks for the feedback",
          speak: "Read aloud", checked: "Checked {date}", overdue: "Not re-checked since {date}", copy: "Copy answer", copied: "Copied", approved: "Approved answer", newChat: "New chat", human: "Talk to a person", humanAsk: "I want to talk to a person", journeys: "Popular topics", tryAsking: "Try asking",
          greeting: "Hi! I answer questions using the bank's official website and show you the source of every answer. I never ask for OTPs, PINs or passwords.",
          error: "Sorry, something went wrong. Please try again.", disclaimer: "Answers come from the bank's website. General information, not financial advice." },
    hinglish: { title: "AU Saathi", placeholder: "Apna sawaal poochiye…", send: "Bhejein",
          open: "Assistant kholein", close: "Band karein", mic: "Bol kar poochiye", listening: "Sun raha hoon…",
          sources: "Sources", helpful: "Madadgar", notHelpful: "Madadgar nahi", thanks: "Feedback ke liye dhanyavaad",
          speak: "Sunein", checked: "{date} ko check kiya", overdue: "{date} ke baad dobara check nahi hua", copy: "Jawab copy karein", copied: "Copy ho gaya", approved: "Manzoor jawab", newChat: "Nayi baatcheet", human: "Insaan se baat karein", humanAsk: "Mujhe kisi insaan se baat karni hai", journeys: "Lokpriya vishay", tryAsking: "Yeh poochiye",
          greeting: "Namaste! Main bank ki official website se jawab deta hoon aur har jawab ka source dikhata hoon. Main kabhi OTP, PIN ya password nahi maangta.",
          error: "Maaf kijiye, kuch gadbad hui. Dobara koshish karein.", disclaimer: "Jawab bank ki website se hain. Yeh general jaankari hai, financial salah nahi." },
    hi: { title: "AU साथी", placeholder: "अपना सवाल पूछें…", send: "भेजें",
          open: "सहायक खोलें", close: "बंद करें", mic: "बोलकर पूछें", listening: "सुन रहा हूँ…",
          sources: "स्रोत", helpful: "उपयोगी", notHelpful: "उपयोगी नहीं", thanks: "प्रतिक्रिया के लिए धन्यवाद",
          speak: "सुनें", checked: "{date} को जाँचा गया", overdue: "{date} के बाद दोबारा नहीं जाँचा गया", copy: "जवाब कॉपी करें", copied: "कॉपी हो गया", approved: "स्वीकृत जवाब", newChat: "नई बातचीत", human: "व्यक्ति से बात करें", humanAsk: "मुझे किसी व्यक्ति से बात करनी है", journeys: "लोकप्रिय विषय", tryAsking: "यह पूछें",
          greeting: "नमस्ते! मैं बैंक की आधिकारिक वेबसाइट से जवाब देता हूँ और हर जवाब का स्रोत दिखाता हूँ। मैं कभी OTP, PIN या पासवर्ड नहीं माँगता।",
          error: "क्षमा करें, कुछ गड़बड़ हुई। फिर से प्रयास करें।", disclaimer: "जवाब बैंक की वेबसाइट से हैं। यह सामान्य जानकारी है, वित्तीय सलाह नहीं।" }
  };

  // Calculator card labels, in the answer's language.
  var CALC_STR = {
    en: { emi: "EMI calculator", fd: "FD calculator", loanAmount: "Loan amount (₹)", depositAmount: "Deposit amount (₹)",
          rate: "Interest rate (% a year)", tenure: "Tenure", years: "years", months: "months", calc: "Calculate",
          useRate: "Use {rate}% from the website", missing: "Please fill in all three fields.", failed: "Please check the numbers and try again." },
    hinglish: { emi: "EMI calculator", fd: "FD calculator", loanAmount: "Loan amount (₹)", depositAmount: "Deposit amount (₹)",
          rate: "Byaj dar (% saalana)", tenure: "Avadhi", years: "saal", months: "mahine", calc: "Calculate karein",
          useRate: "Website ki {rate}% use karein", missing: "Kripya teeno fields bhariye.", failed: "Kripya numbers check karke dobara koshish karein." },
    hi: { emi: "EMI कैलकुलेटर", fd: "FD कैलकुलेटर", loanAmount: "लोन राशि (₹)", depositAmount: "जमा राशि (₹)",
          rate: "ब्याज दर (% सालाना)", tenure: "अवधि", years: "साल", months: "महीने", calc: "गणना करें",
          useRate: "वेबसाइट की {rate}% दर इस्तेमाल करें", missing: "कृपया तीनों जानकारी भरें।", failed: "कृपया आंकड़े जाँचकर फिर से प्रयास करें।" }
  };

  var CSS = [
    ":host{all:initial;--brand:#0F5F66;--accent:#1D4ED8;--ink:#12212B;--muted:#4A5A66;--bg:#fff;--soft:#EEF5F6;--line:#D5E3E5;",
    "font-family:system-ui,-apple-system,'Segoe UI',Roboto,'Noto Sans','Noto Sans Devanagari',sans-serif;font-size:15px;line-height:1.45;color:var(--ink)}",
    "*{box-sizing:border-box}",
    "button{font:inherit;cursor:pointer}",
    ":focus-visible{outline:3px solid var(--accent);outline-offset:2px}",
    ".launcher{position:fixed;bottom:20px;width:60px;height:60px;border-radius:50%;border:0;background:var(--brand);color:#fff;",
    "box-shadow:0 6px 20px rgba(42,15,76,.35);display:flex;align-items:center;justify-content:center;z-index:2147483000}",
    ".launcher svg{width:28px;height:28px}",
    ".right{right:20px}.left{left:20px}",
    ".panel{position:fixed;bottom:92px;width:400px;max-width:calc(100vw - 24px);height:620px;max-height:calc(100vh - 110px);",
    "background:var(--bg);border-radius:16px;box-shadow:0 12px 40px rgba(42,15,76,.28);display:flex;flex-direction:column;overflow:hidden;z-index:2147483001}",
    ".panel[hidden]{display:none}",
    ".inline .panel{position:relative;bottom:auto;right:auto;left:auto;width:100%;max-width:none;height:560px;margin-top:8px;box-shadow:0 4px 18px rgba(42,15,76,.15)}",
    ".head{background:var(--brand);color:#fff;padding:12px 14px;display:flex;align-items:center;gap:8px}",
    ".head h2{font-size:16px;margin:0;flex:1;font-weight:700}",
    ".head select{font:inherit;font-size:13px;border-radius:8px;border:0;padding:4px 6px;background:rgba(255,255,255,.15);color:#fff}",
    ".head select option{color:#000}",
    ".icon-btn{background:transparent;border:0;color:inherit;width:34px;height:34px;border-radius:8px;display:inline-flex;align-items:center;justify-content:center}",
    ".icon-btn:hover{background:rgba(255,255,255,.15)}",
    ".log{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:12px;background:#fff}",
    ".msg{max-width:92%;padding:10px 12px;border-radius:14px;white-space:normal;word-wrap:break-word}",
    ".user{align-self:flex-end;background:var(--accent);color:#fff;border-bottom-right-radius:4px}",
    ".bot{align-self:flex-start;background:var(--soft);border-bottom-left-radius:4px}",
    ".bot p{margin:0 0 8px}.bot p:last-child{margin-bottom:0}",
    ".bot ul{margin:4px 0 8px;padding-left:18px}.bot li{margin:3px 0}",
    ".cite{display:inline-block;min-width:18px;padding:0 4px;margin-left:2px;border-radius:6px;background:var(--brand);color:#fff;font-size:11px;font-weight:700;text-align:center;text-decoration:none;vertical-align:1px}",
    ".sources{margin-top:8px;display:flex;flex-direction:column;gap:6px}",
    ".sources-title{font-size:11px;font-weight:700;letter-spacing:.06em;color:var(--muted);text-transform:uppercase;margin-top:6px}",
    ".approved{display:inline-block;margin:0 0 6px;padding:1px 8px;border-radius:999px;background:var(--soft);color:var(--brand);font-size:12px;font-weight:600}",
    ".src{display:flex;gap:8px;align-items:flex-start;padding:7px 9px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink);text-decoration:none;font-size:13px}",
    ".src:hover{border-color:var(--brand)}",
    ".src b{color:var(--brand)}",
    ".src .checked{display:block;font-style:normal;font-size:11px;color:var(--muted)}.src .checked.overdue{color:#9A3412;font-weight:600}.src .checked span{display:inline;max-width:none}",
    ".src span{display:block;color:var(--muted);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:300px}",
    ".tbl{overflow-x:auto;margin:6px 0 4px;border:1px solid var(--line);border-radius:10px;background:#fff}",
    ".tbl table{border-collapse:collapse;width:100%;font-size:13px}",
    ".tbl th,.tbl td{padding:6px 8px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}",
    ".tbl tr:last-child td{border-bottom:0}",
    ".tbl th{background:var(--soft);color:var(--brand);font-weight:700}",
    ".tbl td:first-child{font-weight:600}",
    ".tbl .na{color:var(--muted);font-style:italic;font-weight:400}",
    ".calc{display:block;margin:8px 0 4px;padding:10px;border:1px solid var(--line);border-radius:12px;background:#fff}",
    ".calc h3{margin:0 0 8px;font-size:14px;color:var(--brand)}",
    ".calc label{display:block;font-size:12px;font-weight:600;color:var(--muted);margin:6px 0 2px}",
    ".calc input,.calc select{font:inherit;font-size:14px;border:1px solid var(--line);border-radius:8px;padding:6px 8px;color:var(--ink);background:#fff}",
    ".calc input{width:100%}.calc .row{display:flex;gap:6px}.calc .row input{flex:1}",
    ".calc .go{margin-top:10px;background:var(--brand);color:#fff;border:0;border-radius:8px;padding:7px 14px;font-weight:700}",
    ".calc .hintrow{display:flex;align-items:center;gap:4px;margin-top:4px}",
    ".calc .hint{border:1px dashed var(--brand);background:var(--soft);color:var(--brand);border-radius:8px;padding:3px 8px;font-size:12px}",
    ".calc .out{margin-top:8px}.calc .out:empty{display:none}",
    ".chips{display:flex;flex-wrap:wrap;gap:6px}",
    ".chip{border:1px solid var(--line);background:#fff;color:var(--brand);border-radius:999px;padding:6px 11px;font-size:13px;font-weight:600}",
    ".chip:hover{background:var(--soft)}",
    ".journeys{display:grid;grid-template-columns:1fr 1fr;gap:8px}",
    ".journey{border:1px solid var(--line);border-radius:12px;background:#fff;padding:10px;text-align:left;color:var(--ink);font-weight:600;font-size:14px}",
    ".journey:hover{border-color:var(--brand);background:var(--soft)}",
    ".label{font-size:12px;font-weight:700;color:var(--muted);margin:2px 0 -4px}",
    ".tools{display:flex;gap:4px;margin-top:6px}",
    ".tools button{border:1px solid var(--line);background:#fff;border-radius:8px;padding:2px 8px;font-size:13px;color:var(--muted)}",
    ".tools button[aria-pressed=true]{background:var(--brand);color:#fff;border-color:var(--brand)}",
    ".note{font-size:12px;color:var(--muted)}",
    "form{display:flex;gap:6px;padding:10px;border-top:1px solid var(--line);background:#fff}",
    "textarea{flex:1;resize:none;font:inherit;border:1px solid var(--line);border-radius:12px;padding:9px 11px;min-height:42px;max-height:120px;color:var(--ink)}",
    "textarea:focus{outline:2px solid var(--brand);border-color:transparent}",
    ".send{background:var(--brand);color:#fff;border:0;border-radius:12px;padding:0 14px;font-weight:700}",
    ".send[disabled]{opacity:.5;cursor:default}",
    ".mic{border:1px solid var(--line);background:#fff;border-radius:12px;width:44px;color:var(--brand);display:flex;align-items:center;justify-content:center}",
    ".mic.on{background:var(--accent);color:#fff;border-color:var(--accent)}",
    ".foot{font-size:11px;color:var(--muted);text-align:center;padding:0 10px 8px;background:#fff}",
    ".foot .human{display:block;margin:0 auto 6px;font:inherit;font-size:12.5px;font-weight:600;color:var(--brand);background:none;border:1px solid currentColor;border-radius:999px;padding:6px 14px;min-height:32px;cursor:pointer}",
    ".foot .human:hover{background:#f1f7f6}",
    ".foot .human:focus-visible{outline:3px solid #1d4ed8;outline-offset:2px}",
    ".typing{display:inline-flex;gap:4px}.typing i{width:6px;height:6px;border-radius:50%;background:var(--muted);animation:b 1s infinite}",
    ".typing i:nth-child(2){animation-delay:.15s}.typing i:nth-child(3){animation-delay:.3s}",
    "@keyframes b{0%,80%,100%{opacity:.3}40%{opacity:1}}",
    ".bar{display:flex;gap:6px;border:2px solid var(--brand);border-radius:999px;padding:4px 4px 4px 16px;background:#fff}",
    ".bar input{flex:1;border:0;font:inherit;outline:none;min-width:0;color:var(--ink)}",
    ".bar button{border:0;border-radius:999px;background:var(--brand);color:#fff;padding:8px 16px;font-weight:700}",
    ".sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}",
    "@media (max-width:600px){.floating .panel{inset:0;width:100vw;max-width:none;height:100%;height:100dvh;max-height:none;border-radius:0;bottom:0}}",
    "@media (pointer:coarse){.tools button{min-width:44px;min-height:40px}.icon-btn{min-width:44px;min-height:44px}.chips button,.opts button{min-height:40px}}",
    "@media (prefers-reduced-motion:reduce){.typing i{animation:none}}"
  ].join("");

  var ICON_CHAT = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 4v-4H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zm3 6a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zm5 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zm5 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z"/></svg>';
  var ICON_NEW = '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';
  var ICON_X = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
  var ICON_MIC = '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/></svg>';

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function safeUrl(u) {
    try { var x = new URL(u); return (x.protocol === "https:" || x.protocol === "http:") ? x.href : "#"; } catch (e) { return "#"; }
  }

  // Render answer text: paragraphs, "- " bullet lists, [n] citation badges. Everything is escaped first.
  function renderAnswer(text, msgId) {
    var blocks = String(text).split(/\n{2,}/);
    return blocks.map(function (b) {
      var lines = b.split("\n");
      var html = "", inList = false;
      lines.forEach(function (line) {
        var isItem = /^\s*[-•]\s+/.test(line);
        var body = esc(line.replace(/^\s*[-•]\s+/, "")).replace(/\[(\d{1,2})\]/g, function (_, n) {
          return '<a class="cite" href="#' + msgId + "-src-" + n + '" aria-label="Source ' + n + '">' + n + "</a>";
        });
        if (isItem) {
          if (!inList) { html += "<ul>"; inList = true; }
          html += (/ \| /.test(line) ? '<li data-row="1">' : "<li>") + body + "</li>";
        } else {
          if (inList) { html += "</ul>"; inList = false; }
          if (body.trim()) html += "<p>" + body + "</p>";
        }
      });
      if (inList) html += "</ul>";
      return html;
    }).join("");
  }

  // A table from the answer: values are quoted from the bank's pages; [n] marks the source.
  function renderTable(t, msgId, missingRx) {
    function badge(n) {
      return n ? ' <a class="cite" href="#' + msgId + "-src-" + n + '" aria-label="Source ' + n + '">' + n + "</a>" : "";
    }
    var byCol = t.cite_by === "column";
    var oneSource = !byCol && t.cites.every(function (n) { return n === t.cites[0]; });  // badge once, in the header
    var head = "<tr>" + t.columns.map(function (c, i) {
      var b = byCol ? (i > 0 ? badge(t.cites[i - 1]) : "") : (oneSource && i === 0 ? badge(t.cites[0]) : "");
      return '<th scope="col">' + esc(c) + b + "</th>";
    }).join("") + "</tr>";
    var body = t.rows.map(function (r, ri) {
      return "<tr>" + r.map(function (v, i) {
        var cls = missingRx.test(v) ? ' class="na"' : "";
        if (i === 0) return '<th scope="row"' + cls + ">" + esc(v) + (!byCol && !oneSource ? badge(t.cites[ri]) : "") + "</th>";
        return "<td" + cls + ">" + esc(v) + "</td>";
      }).join("") + "</tr>";
    }).join("");
    return '<div class="tbl" role="region" tabindex="0" aria-label="' + esc(t.caption || t.columns.slice(1).join(" / ")) +
      '"><table><thead>' + head + "</thead><tbody>" + body + "</tbody></table></div>";
  }

  function sectionLabel(c) {
    var parts = String(c.section || "").split(";").map(function (x) { return x.trim(); })
      .filter(function (x) { return x && x.toLowerCase() !== String(c.title).toLowerCase(); });
    return parts[0] || "";
  }

  // WCAG contrast ratio of a #hex colour against white text.
  function readableOnWhite(hex) {
    if (!hex || !/^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(hex)) return false;
    var h = hex.slice(1); if (h.length === 3) h = h.replace(/(.)/g, "$1$1");
    var lum = [0, 2, 4].map(function (i) {
      var c = parseInt(h.substr(i, 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    var L = 0.2126 * lum[0] + 0.7152 * lum[1] + 0.0722 * lum[2];
    return 1.05 / (L + 0.05) >= 4.5;
  }

  // "Checked 12 Dec" under a source; amber "Not re-checked since ..." when the refresh is overdue.
  function checkedLine(c, w) {
    if (!c.checked_at) return "";
    var d = new Date(c.checked_at * 1000).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });
    return c.overdue ? '<em class="checked overdue"><span aria-hidden="true">⚠ </span>' + esc(w.t("overdue").replace("{date}", d)) + "</em>"
                     : '<em class="checked">' + esc(w.t("checked").replace("{date}", d)) + "</em>";
  }

  function icon(ch) { return '<span aria-hidden="true">' + ch + "</span>"; }  // the button carries the label

  function uid() { return Math.random().toString(36).slice(2, 10); }

  // Chat history lives in sessionStorage: it survives a refresh and moving between pages of the
  // site, and is gone when the tab closes. Long digit runs (card or account numbers) are masked
  // before anything is stored.
  var HIST_KEY = "saathi-history", OPEN_KEY = "saathi-open", MAX_HIST = 40;
  function maskDigits(s) {
    return String(s).replace(/\d(?:[ -]?\d){7,}/g, function (m) {
      var d = m.replace(/\D/g, ""); return "••••" + d.slice(-4);
    });
  }
  function store(key, val) {
    try { if (val === null) sessionStorage.removeItem(key); else sessionStorage.setItem(key, val); } catch (e) {}
  }
  function load(key) { try { return sessionStorage.getItem(key); } catch (e) { return null; } }
  function readHistory() {
    try { var h = JSON.parse(load(HIST_KEY) || "[]"); return Array.isArray(h) ? h : []; } catch (e) { return []; }
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise(function (ok, fail) {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? ok() : fail(); } catch (e) { fail(e); }
      document.body.removeChild(ta);
    });
  }

  class SaathiChat extends HTMLElement {
    constructor() {
      super();
      this.root = this.attachShadow({ mode: "open" });
      this.busy = false;
      this.uiLang = "auto";
      this.speakOn = false;
    }

    cfg(name, dflt) {
      var attr = this.getAttribute(name);
      if (attr !== null) return attr;
      var key = name.replace(/-([a-z])/g, function (_, c) { return c.toUpperCase(); });
      if (this.fromScript && scriptCfg[key] !== undefined) return scriptCfg[key];
      return dflt;
    }

    connectedCallback() {
      if (this._init) return;
      this._init = true;
      this.api = (this.cfg("api", scriptCfg.api || "") || "").replace(/\/$/, "");
      this.key = this.cfg("api-key", scriptCfg.key || "");
      this.mode = this.cfg("mode", "chat");
      this.uiLang = this.cfg("lang", "auto");
      this.position = this.cfg("position", "bottom-right");
      try {
        this.session = sessionStorage.getItem("saathi-session") || uid() + uid();
        sessionStorage.setItem("saathi-session", this.session);
      } catch (e) { this.session = uid() + uid(); }
      this.render();
      var self = this;
      // Reopen a conversation that was open before a refresh or page change, without taking focus.
      if (this.launcher && readHistory().length && load(OPEN_KEY) === "1") this.toggle(true, true);
      // A random id kept for this tab (not reset by "New chat"), so a visitor in a config canary keeps
      // seeing the same variant. Sent as a header, not in the URL.
      var visitor = load("saathi-visitor") || uid() + uid();
      store("saathi-visitor", visitor);
      fetch(this.api + "/v1/config", { headers: Object.assign(this.headers(), { "X-Saathi-Visitor": visitor }) })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (c) { self.applyBranding(c); }).catch(function () {});
    }

    t(k) { var l = this.uiLang === "auto" ? "en" : this.uiLang; return (STR[l] || STR.en)[k]; }

    applyBranding(c) {
      var host = this.root.host;
      var brand = this.cfg("theme", c && c.brandColor);
      var accent = this.cfg("accent", c && c.accentColor);
      // White text sits on both colours, so each must reach WCAG AA contrast (4.5:1) with white.
      if (readableOnWhite(brand)) host.style.setProperty("--brand", brand);
      else if (brand) console.warn("AU Saathi: brand colour " + brand + " is too light for white text; using the default.");
      if (readableOnWhite(accent)) host.style.setProperty("--accent", accent);
      else if (accent) console.warn("AU Saathi: accent colour " + accent + " is too light for white text; using the default.");
      if (c && c.title) this.titleText = c.title;
      if (c && c.greeting) this.greetingText = c.greeting;
      var h = this.root.querySelector(".head h2");
      if (h && this.titleText) h.textContent = this.titleText;
    }

    render() {
      var inline = this.mode === "search-bar";
      var side = this.position === "bottom-left" ? "left" : "right";
      this.root.innerHTML =
        "<style>" + CSS + "</style>" +
        '<div class="wrap ' + (inline ? "inline" : "floating") + '">' +
        (inline
          ? '<form class="bar" role="search"><label class="sr" for="q">' + esc(this.t("placeholder")) + "</label>" +
            '<input id="q" type="search" autocomplete="off" placeholder="' + esc(this.t("placeholder")) + '">' +
            '<button type="submit">' + esc(this.t("send")) + "</button></form>"
          : '<button class="launcher ' + side + '" aria-haspopup="dialog" aria-expanded="false" aria-label="' + esc(this.t("open")) + '">' + ICON_CHAT + "</button>") +
        '<section class="panel ' + side + '" role="dialog" aria-label="' + esc(this.t("title")) + '" hidden>' +
        '<div class="head"><h2>' + esc(this.titleText || this.t("title")) + "</h2>" +
        '<label class="sr" for="lang">Language</label><select id="lang">' +
        '<option value="auto">Auto</option><option value="en">English</option><option value="hinglish">Hinglish</option><option value="hi">हिंदी</option></select>' +
        '<button class="icon-btn new" aria-label="' + esc(this.t("newChat")) + '" title="' + esc(this.t("newChat")) + '">' + ICON_NEW + "</button>" +
        '<button class="icon-btn close" aria-label="' + esc(this.t("close")) + '">' + ICON_X + "</button></div>" +
        '<div class="log" role="log" aria-live="polite" aria-relevant="additions"></div>' +
        '<form class="ask"><label class="sr" for="msg">' + esc(this.t("placeholder")) + "</label>" +
        '<textarea id="msg" rows="1" maxlength="2000" placeholder="' + esc(this.t("placeholder")) + '"></textarea>' +
        '<button type="button" class="mic" aria-label="' + esc(this.t("mic")) + '" aria-pressed="false">' + ICON_MIC + "</button>" +
        '<button type="submit" class="send">' + esc(this.t("send")) + "</button></form>" +
        '<div class="foot"><button type="button" class="human">' + esc(this.t("human")) + "</button> " + esc(this.t("disclaimer")) + "</div>" +
        "</section></div>";

      var r = this.root, self = this;
      this.panel = r.querySelector(".panel");
      this.log = r.querySelector(".log");
      this.input = r.querySelector("#msg");
      this.launcher = r.querySelector(".launcher");
      r.querySelector("#lang").value = this.uiLang;
      r.querySelector("#lang").addEventListener("change", function (e) { self.uiLang = e.target.value; });
      r.querySelector(".close").addEventListener("click", function () { self.toggle(false); });
      r.querySelector(".new").addEventListener("click", function () { self.newChat(); });
      r.querySelector(".human").addEventListener("click", function () { self.send(self.t("humanAsk")); });
      // "#id" links cannot reach into a shadow root, so citation badges move focus to their source card here.
      this.log.addEventListener("click", function (e) {
        var a = e.target.closest && e.target.closest("a.cite");
        if (!a) return;
        var card = r.getElementById(a.getAttribute("href").slice(1));
        e.preventDefault();
        if (card) { var still = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
          card.scrollIntoView({ block: "nearest", behavior: still ? "auto" : "smooth" }); card.focus(); }
      });
      if (this.launcher) this.launcher.addEventListener("click", function () { self.toggle(); });
      r.querySelector(".ask").addEventListener("submit", function (e) { e.preventDefault(); self.send(self.input.value); });
      this.input.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); self.send(self.input.value); }
      });
      this.input.addEventListener("input", function () {
        self.input.style.height = "auto"; self.input.style.height = Math.min(120, self.input.scrollHeight) + "px";
      });
      this.panel.addEventListener("keydown", function (e) { if (e.key === "Escape") self.toggle(false); });
      this.setupMic(r.querySelector(".mic"));
      var bar = r.querySelector(".bar");
      if (bar) bar.addEventListener("submit", function (e) {
        e.preventDefault();
        var q = r.querySelector("#q").value; r.querySelector("#q").value = "";
        self.toggle(true); self.send(q);
      });
    }

    toggle(force, quiet) {
      var open = force === undefined ? this.panel.hidden : force;
      this.panel.hidden = !open;
      if (this.launcher) store(OPEN_KEY, open ? "1" : "0");
      if (this.launcher) {
        this.launcher.setAttribute("aria-expanded", String(open));
        this.launcher.innerHTML = open ? ICON_X : ICON_CHAT;
        this.launcher.setAttribute("aria-label", open ? this.t("close") : this.t("open"));
      }
      if (open) {
        if (!this.started) { this.started = true; readHistory().length ? this.restore() : this.welcome(); }
        if (!quiet) { var input = this.input; setTimeout(function () { input.focus(); }, 30); }
      } else if (this.launcher) {
        this.launcher.focus();
      }
    }

    record(entry) {  // re-read first: a search bar and a chat on one page share the conversation
      store(HIST_KEY, JSON.stringify(readHistory().concat([entry]).slice(-MAX_HIST)));
    }

    restore() {
      var self = this, hist = readHistory(), last = hist.length - 1;
      this.restoring = true;
      hist.forEach(function (e, i) {
        if (e.r === "u") { self.addUser(e.t); return; }
        var bubble = document.createElement("div");
        bubble.className = "msg bot"; bubble.innerHTML = renderAnswer(e.t, e.id);
        self.log.appendChild(bubble);
        self.renderSources(bubble, e.c, e.id);
        self.finish(bubble, e.m || {}, e.d || {}, e.t, e.id, { cites: e.c, chips: i === last });
      });
      this.restoring = false;
      this.scroll();
    }

    newChat() {
      if ("speechSynthesis" in window) speechSynthesis.cancel();
      store(HIST_KEY, null);
      this.session = uid() + uid(); store("saathi-session", this.session);
      this.pendingChips = null;
      this.log.innerHTML = "";
      this.welcome();
      this.input.focus();
    }

    welcome() {
      var self = this;
      this.addBot(this.greetingText || this.t("greeting"));
      this.fetchJSON("/v1/suggestions?lang=" + (this.uiLang === "auto" ? "en" : this.uiLang)).then(function (s) {
        var box = document.createElement("div");
        box.innerHTML = '<p class="label">' + esc(self.t("journeys")) + '</p><div class="journeys"></div>';
        var grid = box.querySelector(".journeys");
        (s.journeys || []).forEach(function (j) {
          var b = document.createElement("button");
          b.className = "journey"; b.type = "button"; b.textContent = j.title;
          b.addEventListener("click", function () { self.journey(j); });
          grid.appendChild(b);
        });
        self.log.appendChild(box);
        self.addChips(s.questions || [], self.t("tryAsking"));
      }).catch(function () {});
    }

    journey(j) {
      var steps = j.steps || [];
      if (steps.length) this.send(steps[0]);
      if (steps.length > 1) this.pendingChips = steps.slice(1);
    }

    addChips(list, label) {
      if (!list || !list.length) return;
      var self = this, wrap = document.createElement("div");
      if (label) { var l = document.createElement("p"); l.className = "label"; l.textContent = label; wrap.appendChild(l); }
      var chips = document.createElement("div"); chips.className = "chips";
      list.slice(0, 4).forEach(function (q) {
        var c = document.createElement("button");
        var msg = typeof q === "string" ? q : q.message;
        c.type = "button"; c.className = "chip"; c.textContent = typeof q === "string" ? q : q.label;
        if (msg !== c.textContent) c.title = msg;
        c.addEventListener("click", function () { self.send(msg); });
        chips.appendChild(c);
      });
      wrap.appendChild(chips);
      this.log.appendChild(wrap);
      this.scroll();
    }

    addUser(text) {
      var d = document.createElement("div");
      d.className = "msg user"; d.textContent = text;
      if (/[\u0900-\u097F]/.test(text)) d.lang = "hi";
      this.log.appendChild(d); this.scroll();
    }

    addBot(text) {
      var d = document.createElement("div");
      d.className = "msg bot"; d.innerHTML = renderAnswer(text, "m" + uid());
      this.log.appendChild(d); this.scroll();
      return d;
    }

    scroll() { var l = this.log; requestAnimationFrame(function () { l.scrollTop = l.scrollHeight; }); }

    headers() {
      return { "Content-Type": "application/json", "X-Saathi-Key": this.key };
    }

    fetchJSON(path) {
      return fetch(this.api + path, { headers: this.headers() }).then(function (r) {
        if (!r.ok) throw new Error(r.status); return r.json();
      });
    }

    send(text) {
      text = (text || "").trim();
      if (!text || this.busy) return;
      this.busy = true;
      this.input.value = ""; this.input.style.height = "auto";
      this.root.querySelector(".send").disabled = true;
      this.addUser(text);
      this.record({ r: "u", t: maskDigits(text) });
      var bubble = document.createElement("div");
      bubble.className = "msg bot"; bubble.setAttribute("aria-busy", "true");
      bubble.innerHTML = '<span class="typing" aria-label="…"><i></i><i></i><i></i></span>';
      this.log.appendChild(bubble); this.scroll();

      this.session = load("saathi-session") || this.session;  // "New chat" in another widget on this page
      var self = this, acc = "", meta = {}, msgId = "m" + uid(), cites = [];
      fetch(this.api + "/v1/chat", {
        method: "POST", headers: this.headers(),
        body: JSON.stringify({ message: text, session_id: this.session, lang: this.uiLang, stream: true })
      }).then(function (res) {
        if (!res.ok || !res.body) throw new Error(res.status);
        var reader = res.body.getReader(), dec = new TextDecoder(), buf = "";
        function pump() {
          return reader.read().then(function (r) {
            if (r.done) return;
            buf += dec.decode(r.value, { stream: true });
            var parts = buf.split("\n\n"); buf = parts.pop();
            parts.forEach(function (evt) {
              var ev = (evt.match(/^event: (.*)$/m) || [])[1];
              var data = (evt.match(/^data: (.*)$/m) || [])[1];
              if (!ev || data === undefined) return;
              var val = JSON.parse(data);
              if (ev === "meta") meta = val;
              else if (ev === "delta") { acc += val; bubble.innerHTML = renderAnswer(acc, msgId); self.scroll(); }
              else if (ev === "citations") { cites = val || []; self.renderSources(bubble, val, msgId); }
              else if (ev === "done") {
                self.record({ r: "b", t: acc, c: cites, d: val, m: { id: meta.id, lang: meta.lang, curated: meta.curated }, id: msgId });
                self.finish(bubble, meta, val, acc, msgId, { cites: cites, chips: true });
              }
            });
            return pump();
          });
        }
        return pump();
      }).catch(function () {
        bubble.innerHTML = renderAnswer(self.t("error"), msgId);
      }).then(function () {
        bubble.removeAttribute("aria-busy");
        self.busy = false;
        self.root.querySelector(".send").disabled = false;
      });
    }

    renderSources(bubble, cites, msgId) {
      if (!cites || !cites.length) return;
      var self = this;
      var box = document.createElement("div");
      box.className = "sources";
      box.innerHTML = '<div class="sources-title">' + esc(this.t("sources")) + "</div>" + cites.map(function (c) {
        return '<a class="src" id="' + msgId + "-src-" + c.n + '" href="' + esc(safeUrl(c.url)) + '" target="_blank" rel="noopener">' +
          "<b>[" + c.n + "]</b><div>" + esc(c.title) + (sectionLabel(c) ? " · " + esc(sectionLabel(c)) : "") +
          "<span>" + esc(c.url) + "</span>" + checkedLine(c, self) + "</div></a>";
      }).join("");
      bubble.appendChild(box);
      this.scroll();
    }

    finish(bubble, meta, done, text, msgId, opts) {
      var self = this;
      opts = opts || {};
      var LANG_TAG = { en: "en-IN", hi: "hi", hinglish: "hi-Latn" };
      if (LANG_TAG[meta.lang]) bubble.lang = LANG_TAG[meta.lang];
      if (meta.curated && !bubble.querySelector(".approved")) {
        var tag = document.createElement("div");
        tag.className = "approved"; tag.textContent = "✓ " + this.t("approved");
        bubble.insertBefore(tag, bubble.firstChild);
      }
      var tools = document.createElement("div");
      tools.className = "tools";
      [["👍", 1, this.t("helpful")], ["👎", -1, this.t("notHelpful")]].forEach(function (b) {
        var btn = document.createElement("button");
        btn.type = "button"; btn.innerHTML = icon(b[0]); btn.setAttribute("aria-label", b[2]); btn.title = b[2]; btn.setAttribute("aria-pressed", "false");
        btn.addEventListener("click", function () {
          tools.querySelectorAll("button[data-fb]").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
          btn.setAttribute("aria-pressed", "true");
          fetch(self.api + "/v1/feedback", { method: "POST", headers: self.headers(),
            body: JSON.stringify({ session_id: self.session, message_id: meta.id || "", rating: b[1] }) });
          btn.title = self.t("thanks");
        });
        btn.setAttribute("data-fb", "1");
        tools.appendChild(btn);
      });
      if ("speechSynthesis" in window) {
        var sp = document.createElement("button");
        sp.type = "button"; sp.innerHTML = icon("🔊"); sp.setAttribute("aria-label", this.t("speak")); sp.title = this.t("speak");
        sp.addEventListener("click", function () { self.speak(text, meta.lang); });
        tools.appendChild(sp);
      }
      var cp = document.createElement("button");
      cp.type = "button"; cp.innerHTML = icon("⧉"); cp.setAttribute("aria-label", this.t("copy")); cp.title = this.t("copy");
      cp.addEventListener("click", function () {
        var src = (opts.cites || []).map(function (c) { return "[" + c.n + "] " + c.title + " - " + c.url; });
        copyText(text + (src.length ? "\n\n" + self.t("sources") + ":\n" + src.join("\n") : "")).then(function () {
          cp.innerHTML = icon("✓"); cp.setAttribute("aria-label", self.t("copied")); cp.title = self.t("copied");
          setTimeout(function () { cp.innerHTML = icon("⧉"); cp.setAttribute("aria-label", self.t("copy")); cp.title = self.t("copy"); }, 1500);
        }).catch(function () {});
      });
      tools.appendChild(cp);
      if (done && done.table) this.showTable(bubble, done.table, msgId);
      if (done && done.calculator) this.showCalculator(bubble, done.calculator, meta.lang, msgId);
      bubble.appendChild(tools);
      if (opts.chips === false) return;
      var options = done && done.clarify && done.clarify.options;
      var next = options && options.length ? options
        : this.pendingChips && this.pendingChips.length ? this.pendingChips : (done && done.suggestions);
      this.pendingChips = null;
      this.addChips(next || []);
    }

    // Swap the text version of the table (bullets) for the real table, placed before the sources.
    showTable(bubble, table, msgId) {
      var labels = table.rows.map(function (r) { return String(r[0]).toLowerCase() + ":"; });
      Array.prototype.forEach.call(bubble.querySelectorAll("li"), function (li) {
        var txt = li.textContent.toLowerCase();
        var covered = table.cite_by === "row" ? li.hasAttribute("data-row")
          : labels.some(function (l) { return txt.indexOf(l) === 0; });
        if (covered) li.parentNode.removeChild(li);
      });
      Array.prototype.forEach.call(bubble.querySelectorAll("ul"), function (ul) { if (!ul.children.length) ul.remove(); });
      var wrap = document.createElement("div");
      wrap.innerHTML = renderTable(table, msgId, /not stated|nahi diya|नहीं दिया|not included/i);
      bubble.insertBefore(wrap.firstChild, bubble.querySelector(".sources"));
    }

    // Calculator card: the customer types every number, including the rate. A rate stated on the
    // website is offered as a button (with its source); it is never filled in automatically.
    showCalculator(bubble, card, lang, msgId) {
      var self = this, S = CALC_STR[lang] || CALC_STR.en, id = msgId + "-calc";
      var years = card.months && card.months % 12 === 0;
      var box = document.createElement("form");
      box.className = "calc"; box.noValidate = true;
      box.innerHTML =
        "<h3>" + esc(S[card.type]) + "</h3>" +
        '<label for="' + id + '-a">' + esc(card.type === "emi" ? S.loanAmount : S.depositAmount) + "</label>" +
        '<input id="' + id + '-a" name="amount" type="number" inputmode="decimal" min="100" step="any" required>' +
        '<label for="' + id + '-r">' + esc(S.rate) + "</label>" +
        '<input id="' + id + '-r" name="rate" type="number" inputmode="decimal" min="0.01" max="36" step="any" required>' +
        (card.rate_hint ? '<div class="hintrow"><button type="button" class="hint">' + esc(S.useRate.replace("{rate}", card.rate_hint.rate)) +
          '</button><a class="cite" href="#' + msgId + "-src-" + card.rate_hint.source + '" aria-label="Source ' + card.rate_hint.source + '">' +
          card.rate_hint.source + "</a></div>" : "") +
        '<label for="' + id + '-t">' + esc(S.tenure) + '</label><div class="row">' +
        '<input id="' + id + '-t" name="tenure" type="number" inputmode="decimal" min="1" step="any" required>' +
        '<select name="unit" aria-label="' + esc(S.tenure) + '"><option value="12">' + esc(S.years) + '</option><option value="1">' +
        esc(S.months) + "</option></select></div>" +
        '<button type="submit" class="go">' + esc(S.calc) + '</button><div class="out" aria-live="polite"></div>';
      var f = box.elements;
      if (card.amount) f.amount.value = card.amount;
      if (card.rate) f.rate.value = card.rate;
      if (card.months) { f.tenure.value = years ? card.months / 12 : card.months; f.unit.value = years ? "12" : "1"; }
      else f.unit.value = card.type === "fd" ? "1" : "12";
      var hint = box.querySelector(".hint");
      if (hint) hint.addEventListener("click", function () {
        f.rate.value = card.rate_hint.rate; f.rate.focus();
      });
      var out = box.querySelector(".out");
      box.addEventListener("submit", function (e) {
        e.preventDefault();
        var amount = parseFloat(f.amount.value), rate = parseFloat(f.rate.value), tenure = parseFloat(f.tenure.value);
        if (!(amount > 0 && rate > 0 && tenure > 0)) { out.textContent = S.missing; return; }
        var months = Math.round(tenure * parseInt(f.unit.value, 10));
        fetch(self.api + "/v1/calc", { method: "POST", headers: self.headers(),
          body: JSON.stringify({ type: card.type, amount: amount, rate: rate, months: months, lang: lang || "en" }) })
          .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
          .then(function (j) { out.innerHTML = renderAnswer(j.text, msgId) + '<p class="note">' + esc(j.note) + "</p>"; self.scroll(); })
          .catch(function () { out.textContent = S.failed; });
      });
      bubble.insertBefore(box, bubble.querySelector(".sources"));
      if (!card.result && !this.restoring) setTimeout(function () { (card.amount ? (card.rate ? f.tenure : f.rate) : f.amount).focus(); }, 0);
    }

    speak(text, lang) {
      try {
        speechSynthesis.cancel();
        var clean = String(text).replace(/\[\d+\]/g, "").replace(/^\s*-\s+/gm, "");
        var u = new SpeechSynthesisUtterance(clean);
        u.lang = lang === "hi" ? "hi-IN" : "en-IN";
        speechSynthesis.speak(u);
      } catch (e) {}
    }

    setupMic(btn) {
      var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) { btn.hidden = true; return; }
      var self = this, rec = null;
      btn.addEventListener("click", function () {
        if (rec) { rec.stop(); return; }
        rec = new SR();
        rec.lang = self.uiLang === "hi" || self.uiLang === "hinglish" ? "hi-IN" : "en-IN";
        rec.interimResults = true; rec.maxAlternatives = 1;
        btn.classList.add("on"); btn.setAttribute("aria-pressed", "true");
        self.input.placeholder = self.t("listening");
        rec.onresult = function (e) {
          var s = ""; for (var i = 0; i < e.results.length; i++) s += e.results[i][0].transcript;
          self.input.value = s;
          if (e.results[e.results.length - 1].isFinal) self.send(s);
        };
        rec.onend = rec.onerror = function () {
          btn.classList.remove("on"); btn.setAttribute("aria-pressed", "false");
          self.input.placeholder = self.t("placeholder"); rec = null;
        };
        rec.start();
      });
    }
  }

  customElements.define("saathi-chat", SaathiChat);

  // Script-tag install: add one floating instance automatically (unless the page placed its own).
  if (script && scriptCfg.key) {
    var mount = function () {
      if (document.querySelector("saathi-chat")) return;
      var el = document.createElement("saathi-chat");
      el.fromScript = true;
      document.body.appendChild(el);
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
    else mount();
  } else if (script) {
    document.querySelectorAll("saathi-chat").forEach(function (el) { el.fromScript = true; });
  }
})();
