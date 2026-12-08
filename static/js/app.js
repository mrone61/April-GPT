const messageInput = document.getElementById("messageInput");
const sendButton = document.getElementById("sendButton");
const messages = document.getElementById("messages");
const welcomeScreen = document.getElementById("welcomeScreen");
const newChatButton = document.getElementById("newChat");
const sidebar = document.getElementById("sidebar");
const openSidebarButton = document.getElementById("openSidebar");
const closeSidebarButton = document.getElementById("closeSidebar");
const mobileOverlay = document.getElementById("mobileOverlay");
const historyList = document.getElementById("historyList");
const connectionStatus = document.querySelector(".connection-status");
const currentUsernameElement = document.getElementById("currentUsername");
const userAvatarElement = document.getElementById("userAvatar");
const logoutButton = document.getElementById("logoutButton");
const stopButton = document.getElementById("stopButton");
const typingIndicatorEl = document.getElementById("typingIndicator");
const settingsButton = document.getElementById("settingsButton");
const settingsModal = document.getElementById("settingsModal");
const settingsOverlay = document.getElementById("settingsOverlay");
const closeSettingsButton = document.getElementById("closeSettingsButton");
const openDeleteAccountButton = document.getElementById("openDeleteAccountButton");
const deleteAccountModal = document.getElementById("deleteAccountModal");
const deleteAccountOverlay = document.getElementById("deleteAccountOverlay");
const closeDeleteAccountButton = document.getElementById("closeDeleteAccountButton");
const cancelDeleteAccountButton = document.getElementById("cancelDeleteAccountButton");
const deleteAccountForm = document.getElementById("deleteAccountForm");
const deleteConfirmInput = document.getElementById("deleteConfirmInput");
const deletePasswordInput = document.getElementById("deletePasswordInput");
const deleteOtpInput = document.getElementById("deleteOtpInput");
const requestDeleteOtpButton = document.getElementById("requestDeleteOtpButton");
const deleteOtpHint = document.getElementById("deleteOtpHint");
const deleteAccountError = document.getElementById("deleteAccountError");
const confirmDeleteAccountButton = document.getElementById("confirmDeleteAccountButton");
const settingsUsername = document.getElementById("settingsUsername");
const settingsUserEmail = document.getElementById("settingsUserEmail");
const settingsUserAvatar = document.getElementById("settingsUserAvatar");

const API = { chat: "/api/chat", status: "/api/status", me: "/api/me", logout: "/logout", conversations: "/api/conversations", requestDeleteOtp: "/api/account/request-delete-otp", deleteAccount: "/api/account/delete", translate: "/api/translate" };
const STORAGE_PREFIX = "april_gpt_current_conversation_user_";
const MAX_MESSAGE_LENGTH = 8000;
const MUTATING_METHODS = ["POST", "PUT", "PATCH", "DELETE"];
const AWAY_LOGOUT_MS = 60 * 1000;

let currentConversationId = null;
let currentUser = null;
let currentStorageKey = null;
let isLoading = false;
let isHistoryLoading = false;
let historyRefreshRequested = false;
let historyRefreshPromise = null;
let isLoggingOut = false;
let initializationStarted = false;
let awayTimer = null;
let awayStartTime = 0;
let hiddenSince = 0;
let lastActivityTime = Date.now();
let lastSpeakerClickTime = 0;
let currentChatController = null;
let deleteOtpCountdown = null;
let deleteOtpSecondsLeft = 0;
let isDeletingAccount = false;

// ===== SPEAKER - 1x NGOMONG LANGSUNG =====
let currentSpeakingButton = null;
let isTranslating = false;
let currentUtterance = null;
let speechResumeTimer = null;
const SPEAKER_ICON = '<i class="fa-solid fa-volume-high"></i>';
const STOP_ICON = '<i class="fa-solid fa-stop"></i>';
const LOADING_ICON = '<i class="fa-solid fa-spinner fa-spin"></i>';

function cleanTextForSpeech(text) {
    if (!text) return "";
    let out = String(text);
    out = out.replace(/_{2,}/g, " ");
    out = out.replace(/-{3,}/g, " ");
    out = out.replace(/={3,}/g, " ");
    out = out.replace(/\*{3,}/g, " ");
    out = out.replace(/_{1,}/g, " ");
    out = out.replace(/[\r\n]+/g, " ");
    out = out.replace(/\s+/g, " ");
    out = cleanLatex(out);
    out = out.replace(/```[\s\S]*?```/g, " ");
    out = out.replace(/`([^`]+)`/g, "$1");
    out = out.replace(/\*\*([^*]+)\*\*/g, "$1");
    out = out.replace(/__([^_]+)__/g, "$1");
    out = out.replace(/\*([^*]+)\*/g, "$1");
    out = out.replace(/_([^_]+)_/g, "$1");
    out = out.replace(/^#{1,6}\s+/gm, "");
    out = out.replace(/^>\s+/gm, "");
    out = out.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
    out = out.replace(/https?:\/\/\S+/g, " ");
    out = out.replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2300}-\u{23FF}\u{2B50}-\u{2B55}\u{200D}\u{FE0F}\u{00A9}\u{00AE}\u{203C}\u{2049}\u{2122}\u{2139}\u{2194}-\u{21AA}\u{231A}-\u{231B}\u{2328}\u{23CF}\u{23E9}-\u{23F3}\u{23FD}\u{24C2}\u{25AA}-\u{25AB}\u{25B6}\u{25C0}\u{25FB}-\u{25FE}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/gu, "");
    out = out.replace(/\uFE0F/g, "");
    out = out.replace(/[\u{1F1E6}-\u{1F1FF}]{2}/gu, "");
    out = out.replace(/[:;]-?[)D(|Pp]/g, " ");
    out = out.replace(/[_=\-—–]{2,}/g, " ");
    out = out.replace(/_{1,}/g, " ");
    out = out.replace(/-{2,}/g, " ");
    out = out.replace(/={2,}/g, " ");
    out = out.split(" ").map(w => w.trim()).filter(w => w.length > 0).join(" ");
    out = out.replace(/(\d+)\s*-\s*(\d+)/g, "$1 to $2");
    out = out.replace(/\s*[-_\u2013\u2014]\s*/g, " ");
    out = out.replace(/[*#_`~|]/g, " ");
    out = out.replace(/\s+/g, " ").trim();
    out = out.replace(/\.{2,}/g, ".");
    out = out.replace(/\s+,\s+/g, ", ");
    out = out.replace(/\s+\.\s+/g, ". ");
    out = out.replace(/\s+/g, " ").trim();
    out = out.replace(/\bminus\b/gi, " ");
    out = out.replace(/\bunderscore\b/gi, " ");
    out = out.replace(/\s+/g, " ").trim();
    return out.slice(0, 8000);
}

function startSpeechKeepAlive() {
    stopSpeechKeepAlive();
    speechResumeTimer = setInterval(() => {
        if (currentUtterance && "speechSynthesis" in window) {
            try { window.speechSynthesis.resume(); } catch(e) {}
        }
    }, 2500);
}

function stopSpeechKeepAlive() {
    if (speechResumeTimer) { clearInterval(speechResumeTimer); speechResumeTimer = null; }
}

function stopSpeaking() {
    lastSpeakerClickTime = Date.now();
    lastActivityTime = Date.now();
    clearAwayTimer();
    stopSpeechKeepAlive();
    if (currentUtterance) {
        try { window.speechSynthesis.cancel(); } catch(e) {}
        currentUtterance = null;
    }
    if ("speechSynthesis" in window) {
        try { window.speechSynthesis.cancel(); } catch(e) {}
    }
    document.querySelectorAll(".ai-actions button.is-speaking").forEach(b => {
        b.classList.remove("is-speaking");
        if (b.dataset.originalHtml) b.innerHTML = b.dataset.originalHtml;
    });
    currentSpeakingButton = null;
}

function speakTextEnglish(rawText, button) {
    if (!("speechSynthesis" in window)) {
        alert("Browser HP kamu tidak mendukung suara. Coba pakai Chrome terbaru.");
        return;
    }
    lastSpeakerClickTime = Date.now();
    lastActivityTime = Date.now();
    clearAwayTimer();
    try { window.speechSynthesis.getVoices(); } catch(e) {}
    stopSpeaking();
    lastSpeakerClickTime = Date.now();
    lastActivityTime = Date.now();
    clearAwayTimer();
    const cleaned = cleanTextForSpeech(rawText);
    if (!cleaned) return;
    if (button) {
        if (!button.dataset.originalHtml) button.dataset.originalHtml = button.innerHTML;
        button.classList.add("is-speaking");
        currentSpeakingButton = button;
    }
    const utterance = new SpeechSynthesisUtterance(cleaned);
    utterance.lang = "en-US";
    utterance.rate = 0.95;
    utterance.pitch = 1.05;
    utterance.volume = 1;
    try {
        const voices = window.speechSynthesis.getVoices() || [];
        const voice = voices.find(v => v.lang && v.lang.toLowerCase() === "en-us" && v.name.toLowerCase().includes("natural")) ||
                      voices.find(v => v.lang && v.lang.toLowerCase() === "en-us") ||
                      voices.find(v => v.lang && v.lang.toLowerCase().startsWith("en")) || null;
        if (voice) utterance.voice = voice;
    } catch(e) {}
    currentUtterance = utterance;
    utterance.onend = () => {
        stopSpeechKeepAlive();
        currentUtterance = null;
        lastActivityTime = Date.now();
        clearAwayTimer();
        if (button) {
            button.classList.remove("is-speaking");
            if (button.dataset.originalHtml) button.innerHTML = button.dataset.originalHtml;
            if (currentSpeakingButton === button) currentSpeakingButton = null;
        }
    };
    utterance.onerror = () => {
        stopSpeechKeepAlive();
        currentUtterance = null;
        lastActivityTime = Date.now();
        clearAwayTimer();
        if (button) {
            button.classList.remove("is-speaking");
            if (button.dataset.originalHtml) button.innerHTML = button.dataset.originalHtml;
        }
    };
    startSpeechKeepAlive();
    window.speechSynthesis.speak(utterance);
}

async function speakEnglish(originalText, button) {
    lastSpeakerClickTime = Date.now();
    lastActivityTime = Date.now();
    clearAwayTimer();
    if (isTranslating) return;
    if (button) {
        if (!button.dataset.originalHtml) button.dataset.originalHtml = button.innerHTML;
        button.disabled = true;
        button.innerHTML = LOADING_ICON;
    }
    isTranslating = true;
    try {
        const data = await apiRequest(API.translate, { method: "POST", body: JSON.stringify({ text: originalText, target_language: "en" }) });
        const translated = data.translated || originalText;
        if (button) { button.disabled = false; button.innerHTML = button.dataset.originalHtml; }
        isTranslating = false;
        speakTextEnglish(translated, button);
    } catch (error) {
        console.error("TRANSLATE ERROR:", error);
        if (button) { button.disabled = false; button.innerHTML = button.dataset.originalHtml; }
        isTranslating = false;
        alert("Gagal menerjemahkan: " + error.message);
    }
}

if (window.marked) { marked.setOptions({ gfm: true, breaks: true }); }

function cleanLatex(text) {
    if (!text) return text;
    let out = String(text);
    out = out.replace(/\$\s*\\rightarrow\s*\$/g, " -> ");
    out = out.replace(/\$\s*\\leftarrow\s*\$/g, " <- ");
    out = out.replace(/\$\s*\\Rightarrow\s*\$/g, " => ");
    out = out.replace(/\$\s*\\Leftarrow\s*\$/g, " <= ");
    out = out.replace(/\$\s*\\leftrightarrow\s*\$/g, " <-> ");
    out = out.replace(/\\rightarrow/g, " -> ");
    out = out.replace(/\\leftarrow/g, " <- ");
    out = out.replace(/\\Rightarrow/g, " => ");
    out = out.replace(/\\Leftarrow/g, " <= ");
    out = out.replace(/\\leftrightarrow/g, " <-> ");
    out = out.replace(/\$\s*\\alpha\s*\$/g, "alpha");
    out = out.replace(/\$\s*\\beta\s*\$/g, "beta");
    out = out.replace(/\$\s*\\gamma\s*\$/g, "gamma");
    out = out.replace(/\$\s*\\delta\s*\$/g, "delta");
    out = out.replace(/\$\s*\\times\s*\$/g, " x ");
    out = out.replace(/\$\s*\\div\s*\$/g, " / ");
    out = out.replace(/\$\s*\\pm\s*\$/g, " +/- ");
    out = out.replace(/\\times/g, " x ");
    out = out.replace(/\\div/g, " / ");
    out = out.replace(/\\pm/g, " +/- ");
    out = out.replace(/\\alpha/g, "alpha");
    out = out.replace(/\\beta/g, "beta");
    out = out.replace(/\\gamma/g, "gamma");
    out = out.replace(/\\delta/g, "delta");
    out = out.replace(/\$\$([\s\S]*?)\$\$/g, "$1");
    out = out.replace(/\$([^$\n]+)\$/g, "$1");
    return out;
}

function getCSRFToken() {
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    if (csrfMeta) {
        const token = csrfMeta.getAttribute("content");
        if (token && token.trim()) return token.trim();
    }
    const csrfInput = document.querySelector('input[name="csrf_token"]');
    if (csrfInput && csrfInput.value) return csrfInput.value.trim();
    return "";
}

function updateCSRFToken(token) {
    if (!token || typeof token !== "string") return;
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    if (csrfMeta) csrfMeta.setAttribute("content", token);
}

async function readResponseData(response) {
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
        try { return await response.json(); } catch (error) { throw new Error("Server mengirim JSON yang tidak valid."); }
    }
    const text = await response.text();
    if (!text) return {};
    return { message: text.slice(0, 500) };
}

async function apiRequest(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = new Headers(options.headers || {});
    if (options.body && typeof options.body === "string" && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
    }
    if (MUTATING_METHODS.includes(method)) {
        const csrfToken = getCSRFToken();
        if (!csrfToken) throw new Error("Token keamanan tidak ditemukan. Silakan muat ulang halaman.");
        headers.set("X-CSRF-Token", csrfToken);
    }
    let response;
    try {
        response = await fetch(url, { ...options, method, headers, credentials: "same-origin" });
    } catch (error) {
        if (error.name === "AbortError") throw error;
        throw new Error("Tidak dapat terhubung ke server April GPT. Periksa koneksi Flask.");
    }
    if (response.status === 401) {
        if (url === API.me) {
            window.location.replace("/login");
        }
        throw new Error("Sesi login berakhir. Silakan muat ulang halaman dan login kembali.");
    }
    const data = await readResponseData(response);
    if (response.status === 403) throw new Error(data.error || data.message || "Permintaan ditolak. Token keamanan tidak valid atau kedaluwarsa. Muat ulang halaman.");
    if (!response.ok) throw new Error(data.error || data.message || `Server mengalami kesalahan HTTP ${response.status}.`);
    if (data.success === false) throw new Error(data.error || data.message || "Permintaan gagal diproses oleh server.");
    return data;
}

async function loadCurrentUser() {
    const data = await apiRequest(API.me, { method: "GET" });
    if (!data.user || data.user.id === undefined || data.user.id === null) throw new Error("Informasi akun tidak ditemukan.");
    currentUser = data.user;
    currentStorageKey = STORAGE_PREFIX + String(currentUser.id);
    updateUserInterface(currentUser);
    return currentUser;
}

function updateUserInterface(user) {
    if (!user) return;
    const username = user.username || "User";
    if (currentUsernameElement) currentUsernameElement.textContent = username;
    if (userAvatarElement) userAvatarElement.textContent = username.charAt(0).toUpperCase();
    if (settingsUsername) settingsUsername.textContent = username;
    if (settingsUserAvatar) settingsUserAvatar.textContent = username.charAt(0).toUpperCase();
    if (settingsUserEmail && user.email) settingsUserEmail.textContent = user.email;
    document.querySelectorAll("[data-current-username]").forEach(element => { element.textContent = username; });
}

async function logoutUser() {
    if (isLoggingOut) return;
    stopSpeaking();
    const confirmationMessage = isLoading ? "April GPT masih memproses pesan. Tetap logout?" : "Apakah kamu yakin ingin logout dari April GPT?";
    if (!confirm(confirmationMessage)) return;
    const csrfToken = getCSRFToken();
    if (!csrfToken) { alert("Token keamanan tidak ditemukan. Muat ulang halaman sebelum logout."); return; }
    isLoggingOut = true;
    if (logoutButton) logoutButton.disabled = true;
    try {
        const headers = new Headers();
        headers.set("Content-Type", "application/x-www-form-urlencoded");
        headers.set("X-CSRF-Token", csrfToken);
        const response = await fetch(API.logout, { method: "POST", headers, body: new URLSearchParams({ csrf_token: csrfToken }), credentials: "same-origin", redirect: "follow" });
        if (!response.ok) {
            const data = await readResponseData(response);
            throw new Error(data.error || data.message || "Logout gagal diproses.");
        }
        if (currentStorageKey) { try { localStorage.removeItem(currentStorageKey); } catch (error) { console.error("LOCAL STORAGE ERROR:", error); } }
        currentConversationId = null; currentUser = null; currentStorageKey = null;
        window.location.replace("/login");
    } catch (error) {
        console.error("LOGOUT ERROR:", error);
        alert("Gagal logout: " + error.message);
        isLoggingOut = false;
        if (logoutButton) logoutButton.disabled = false;
    }
}

if (logoutButton) logoutButton.addEventListener("click", logoutUser);

function clearAwayTimer() { if (awayTimer) { clearTimeout(awayTimer); awayTimer = null; } }

function isAccountModalOpen() {
    const deleteOpen = deleteAccountModal && deleteAccountModal.style.display !== "none" && deleteAccountModal.style.display !== "";
    const settingsOpen = settingsModal && settingsModal.style.display !== "none" && settingsModal.style.display !== "";
    return !!(deleteOpen || settingsOpen);
}

function markActivity() {
    lastActivityTime = Date.now();
    // Kalau user balik / aktif, reset hiddenSince juga
    // Jadi timer lama nggak kehitung lagi
    clearAwayTimer();
}

// ===== AUTO LOGOUT: CUMA KALAU BENERAN NINGGALIN BROWSER BUKA APLIKASI LAIN =====
function startAwayTimer() {
    if (isLoggingOut) return;
    if (awayTimer) return;
    if (isAccountModalOpen()) return;
    // Syarat 1: Harus beneran hidden. Kalau masih kelihatan / keyboard kebuka, JANGAN mulai.
    // Keyboard kebuka itu document.hidden = false, jadi aman.
    if (!document.hidden) return;
    // Syarat 2: Jangan mulai kalau lagi ngomong / translate
    if (currentUtterance) return;
    if (isTranslating) return;
    if (Date.now() - lastSpeakerClickTime < AWAY_LOGOUT_MS) return;
    // Catat kapan mulai hidden
    if (!hiddenSince) hiddenSince = Date.now();
    awayStartTime = Date.now();
    awayTimer = setTimeout(() => { autoLogoutAway(); }, AWAY_LOGOUT_MS);
}

function stopAwayTimer() {
    clearAwayTimer();
    hiddenSince = 0;
}

async function autoLogoutAway() {
    clearAwayTimer();
    if (isLoggingOut) return;
    if (isAccountModalOpen()) return;
    // CEK ULANG 3 SYARAT, HARUS LOLOS SEMUA BARU LOGOUT:
    // 1. Masih hidden? Kalau udah balik ke browser, BATAL.
    if (!document.hidden) { hiddenSince = 0; return; }
    // 2. Hidden-nya udah 60 detik terus-terusan? Kalau baru hidden sebentar, BATAL.
    // Ini yang bedain "pindah aplikasi sebentar" vs "beneran ninggalin browser"
    const hiddenDuration = hiddenSince ? (Date.now() - hiddenSince) : 0;
    if (hiddenDuration < AWAY_LOGOUT_MS) { return; }
    // 3. Nggak ada aktivitas 60 detik? Kalau baru ngetik / klik speaker, BATAL.
    const idleTime = Date.now() - lastActivityTime;
    if (idleTime < AWAY_LOGOUT_MS) return;
    if (Date.now() - lastSpeakerClickTime < AWAY_LOGOUT_MS) return;
    // 4. Lagi ngomong / translate? BATAL.
    if (currentUtterance) return;
    if (isTranslating) return;
    if (document.activeElement === messageInput) return;
    // Lolos semua = beneran ninggalin browser buka aplikasi lain 60 detik -> baru logout
    isLoggingOut = true;
    const csrfToken = getCSRFToken();
    try {
        if (csrfToken) {
            const headers = new Headers();
            headers.set("Content-Type", "application/x-www-form-urlencoded");
            headers.set("X-CSRF-Token", csrfToken);
            await fetch(API.logout, { method: "POST", headers, body: new URLSearchParams({ csrf_token: csrfToken }), credentials: "same-origin", keepalive: true });
        }
    } catch (error) { console.warn("AUTO LOGOUT REQUEST ERROR:", error); }
    if (currentStorageKey) { try { localStorage.removeItem(currentStorageKey); } catch (error) { console.error("LOCAL STORAGE ERROR:", error); } }
    currentConversationId = null; currentUser = null; currentStorageKey = null;
    window.location.replace("/login");
}

function initializeAwayLogout() {
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
            // Baru ninggalin browser -> catat waktu + mulai timer
            hiddenSince = Date.now();
            startAwayTimer();
        } else {
            // Balik lagi ke browser -> batalin semua, reset hiddenSince
            hiddenSince = 0;
            markActivity();
        }
    });
    window.addEventListener("focus", () => { hiddenSince = 0; markActivity(); });
    window.addEventListener("pageshow", () => { hiddenSince = 0; markActivity(); });
    // Semua aktivitas di DALAM browser = batalin timer
    // Ngetik, klik, sentuh, scroll, klik speaker = masih di dalam browser
    ["keydown", "keyup", "input", "click", "touchstart", "touchend", "scroll", "mousemove", "wheel"].forEach(evt => {
        document.addEventListener(evt, () => { markActivity(); }, { passive: true });
    });
    // TIDAK ADA window blur - blur itu yang bikin logout pas keyboard kebuka
    // Keyboard kebuka = document.hidden tetap false, jadi nggak akan logout
}

function initializeProfessorMode() {
    document.querySelectorAll(".professor-chip").forEach(btn => {
        btn.addEventListener("click", () => {
            const prompt = btn.dataset.prompt;
            if (prompt) { sendMessage(prompt); }
        });
    });
}

function showStopButton() { if (stopButton) stopButton.style.display = "inline-flex"; }
function hideStopButton() { if (stopButton) stopButton.style.display = "none"; }

function initializeStopButton() {
    if (!stopButton) return;
    stopButton.addEventListener("click", () => {
        if (currentChatController) { currentChatController.abort(); }
    });
}

function saveCurrentConversationId(id) {
    currentConversationId = id || null;
    if (!currentStorageKey) return;
    try {
        if (currentConversationId) { localStorage.setItem(currentStorageKey, String(currentConversationId)); }
        else { localStorage.removeItem(currentStorageKey); }
    } catch (error) { console.error("GAGAL MENYIMPAN CONVERSATION ID:", error); }
}

function getStoredConversationId() {
    if (!currentStorageKey) return null;
    try { return localStorage.getItem(currentStorageKey); }
    catch (error) { console.error("GAGAL MEMBACA CONVERSATION ID:", error); return null; }
}

function renderMarkdown(content) {
    if (!window.marked || !window.DOMPurify) return null;
    try {
        const cleaned = cleanLatex(String(content));
        const rawHTML = marked.parse(cleaned);
        return DOMPurify.sanitize(rawHTML, { USE_PROFILES: { html: true } });
    } catch (error) { console.error("MARKDOWN RENDERING ERROR:", error); return null; }
}

async function copyText(text) {
    try {
        if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(String(text)); return true; }
    } catch (error) { console.warn("Clipboard API unavailable:", error); }
    const temporaryInput = document.createElement("textarea");
    temporaryInput.value = String(text);
    temporaryInput.style.position = "fixed"; temporaryInput.style.left = "-9999px"; temporaryInput.style.top = "0";
    document.body.appendChild(temporaryInput);
    temporaryInput.focus(); temporaryInput.select();
    let success = false;
    try { success = document.execCommand("copy"); } catch (error) { console.error("COPY FALLBACK ERROR:", error); }
    temporaryInput.remove();
    return success;
}

function addCodeButtons(container) {
    if (!container) return;
    const codeBlocks = container.querySelectorAll("pre");
    codeBlocks.forEach(block => {
        if (block.parentElement && block.parentElement.classList.contains("code-container")) return;
        const wrapper = document.createElement("div");
        wrapper.className = "code-container";
        block.parentNode.insertBefore(wrapper, block);
        wrapper.appendChild(block);
        const button = document.createElement("button");
        button.type = "button"; button.className = "code-copy-button";
        button.innerHTML = `<i class="fa-regular fa-copy"></i> Copy`;
        button.addEventListener("click", async () => {
            const code = block.querySelector("code");
            if (!code) return;
            const success = await copyText(code.textContent);
            button.innerHTML = success ? '<i class="fa-solid fa-check"></i> Copied' : "Copy failed";
            setTimeout(() => { button.innerHTML = `<i class="fa-regular fa-copy"></i> Copy`; }, 1500);
        });
        wrapper.appendChild(button);
    });
}

function scrollToBottom() {
    const chatContainer = document.getElementById("chatContainer");
    if (!chatContainer) return;
    chatContainer.scrollTo({ top: chatContainer.scrollHeight, behavior: "smooth" });
}

function getCurrentTime() { return new Date().toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" }); }

function formatMessageTime(dateValue) {
    if (!dateValue) return getCurrentTime();
    const date = new Date(dateValue);
    if (Number.isNaN(date.getTime())) return getCurrentTime();
    return date.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" });
}

function addMessage(role, content, createdAt = null) {
    if (!messages) return null;
    const message = document.createElement("div");
    message.className = `message ${role}`;
    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    const avatarIcon = document.createElement("i");
    avatarIcon.className = role === "user" ? "fa-solid fa-user" : "fa-solid fa-graduation-cap";
    avatar.appendChild(avatarIcon);
    const messageContent = document.createElement("div");
    messageContent.className = "message-content";
    const messageHeader = document.createElement("div");
    messageHeader.className = "message-name";
    const name = document.createElement("span");
    name.textContent = role === "user" ? "You" : "April GPT";
    const time = document.createElement("small");
    time.textContent = formatMessageTime(createdAt);
    messageHeader.appendChild(name); messageHeader.appendChild(time);
    const text = document.createElement("div");
    text.className = "message-text";
    if (role === "ai") {
        const formattedContent = renderMarkdown(content);
        if (formattedContent !== null) { text.innerHTML = formattedContent; addCodeButtons(text); }
        else { text.textContent = cleanLatex(content); }
    } else { text.textContent = content; }
    messageContent.appendChild(messageHeader);
    messageContent.appendChild(text);
    if (role === "ai") {
        const actions = document.createElement("div");
        actions.className = "message-actions ai-actions";
        const speakBtn = document.createElement("button");
        speakBtn.type = "button";
        speakBtn.className = "ai-icon-btn";
        speakBtn.innerHTML = SPEAKER_ICON;
        speakBtn.title = "Listen in English";
        speakBtn.setAttribute("aria-label", "Listen in English");
        speakBtn.addEventListener("click", () => {
            lastSpeakerClickTime = Date.now();
            lastActivityTime = Date.now();
            clearAwayTimer();
            speakEnglish(content, speakBtn);
        });
        actions.appendChild(speakBtn);
        const stopSpeakBtn = document.createElement("button");
        stopSpeakBtn.type = "button";
        stopSpeakBtn.className = "ai-icon-btn";
        stopSpeakBtn.dataset.action = "stop";
        stopSpeakBtn.innerHTML = STOP_ICON;
        stopSpeakBtn.title = "Stop audio";
        stopSpeakBtn.setAttribute("aria-label", "Stop audio");
        stopSpeakBtn.addEventListener("click", () => {
            lastSpeakerClickTime = Date.now();
            lastActivityTime = Date.now();
            clearAwayTimer();
            stopSpeaking();
        });
        actions.appendChild(stopSpeakBtn);
        messageContent.appendChild(actions);
    }
    message.appendChild(avatar);
    message.appendChild(messageContent);
    messages.appendChild(message);
    scrollToBottom();
    return message;
}

function showTyping() {
    if (typingIndicatorEl) { typingIndicatorEl.style.display = "flex"; scrollToBottom(); return; }
    if (document.getElementById("typingIndicator") || !messages) return;
    const typing = document.createElement("div");
    typing.className = "message ai"; typing.id = "typingIndicator";
    const avatar = document.createElement("div"); avatar.className = "message-avatar";
    const icon = document.createElement("i"); icon.className = "fa-solid fa-graduation-cap"; avatar.appendChild(icon);
    const content = document.createElement("div"); content.className = "message-content";
    const header = document.createElement("div"); header.className = "message-name";
    const name = document.createElement("span"); name.textContent = "April GPT";
    const status = document.createElement("small"); status.textContent = "Thinking...";
    header.appendChild(name); header.appendChild(status);
    const indicator = document.createElement("div"); indicator.className = "typing-indicator";
    for (let i = 0; i < 3; i++) { const dot = document.createElement("span"); indicator.appendChild(dot); }
    content.appendChild(header); content.appendChild(indicator);
    typing.appendChild(avatar); typing.appendChild(content);
    messages.appendChild(typing); scrollToBottom();
}

function removeTyping() {
    if (typingIndicatorEl) typingIndicatorEl.style.display = "none";
    const typing = document.getElementById("typingIndicator");
    if (typing && typing !== typingIndicatorEl) typing.remove();
}

function setLoading(state) {
    isLoading = Boolean(state);
    if (sendButton) {
        sendButton.disabled = isLoading;
        sendButton.innerHTML = isLoading ? '<i class="fa-solid fa-spinner fa-spin"></i>' : '<i class="fa-solid fa-arrow-up"></i>';
        sendButton.title = isLoading ? "April GPT is thinking..." : "Send message";
    }
    if (messageInput) messageInput.disabled = isLoggingOut;
    if (isLoading) showStopButton(); else hideStopButton();
}

function showWelcomeScreen() { if (welcomeScreen) welcomeScreen.style.display = "flex"; }
function hideWelcomeScreen() { if (welcomeScreen) welcomeScreen.style.display = "none"; }

function formatHistoryDate(dateValue) {
    if (!dateValue) return "";
    const date = new Date(dateValue);
    if (Number.isNaN(date.getTime())) return "";
    const now = new Date();
    const isToday = date.getDate() === now.getDate() && date.getMonth() === now.getMonth() && date.getFullYear() === now.getFullYear();
    if (isToday) return date.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" });
    return date.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: date.getFullYear() === now.getFullYear() ? undefined : "numeric" });
}

function renderEmptyHistory(message = "Belum ada percakapan.") {
    if (!historyList) return;
    historyList.innerHTML = "";
    const empty = document.createElement("div");
    empty.className = "empty-history"; empty.id = "emptyHistory";
    const icon = document.createElement("i"); icon.className = "fa-regular fa-clock";
    const paragraph = document.createElement("p"); paragraph.textContent = message;
    empty.appendChild(icon); empty.appendChild(paragraph);
    historyList.appendChild(empty);
}

function renderConversationHistory(conversations) {
    if (!historyList) return;
    historyList.innerHTML = "";
    if (!Array.isArray(conversations) || conversations.length === 0) { renderEmptyHistory(); return; }
    conversations.forEach(conversation => {
        if (!conversation || conversation.id === undefined || conversation.id === null) return;
        const item = document.createElement("div");
        item.className = "history-item";
        item.dataset.conversationId = String(conversation.id);
        if (currentConversationId && String(conversation.id) === String(currentConversationId)) item.classList.add("active");
        const openButton = document.createElement("button");
        openButton.type = "button"; openButton.className = "history-open-button"; openButton.title = conversation.title || "Percakapan";
        const icon = document.createElement("i"); icon.className = "fa-regular fa-message";
        const textWrapper = document.createElement("div"); textWrapper.className = "history-text";
        const title = document.createElement("span"); title.className = "history-title"; title.textContent = conversation.title || "Percakapan baru";
        const date = document.createElement("small"); date.className = "history-date"; date.textContent = formatHistoryDate(conversation.updated_at || conversation.created_at);
        textWrapper.appendChild(title); textWrapper.appendChild(date);
        openButton.appendChild(icon); openButton.appendChild(textWrapper);
        const deleteButton = document.createElement("button");
        deleteButton.type = "button"; deleteButton.className = "history-delete-button"; deleteButton.title = "Hapus percakapan";
        deleteButton.setAttribute("aria-label", "Hapus percakapan");
        deleteButton.innerHTML = `<i class="fa-regular fa-trash-can"></i>`;
        openButton.addEventListener("click", () => { loadConversation(conversation.id); });
        deleteButton.addEventListener("click", event => { event.stopPropagation(); deleteConversationById(conversation.id); });
        item.appendChild(openButton); item.appendChild(deleteButton);
        historyList.appendChild(item);
    });
}

async function refreshConversationList() {
    if (!historyList || !currentUser) return [];
    if (isHistoryLoading) { historyRefreshRequested = true; return historyRefreshPromise || []; }
    isHistoryLoading = true;
    historyRefreshPromise = (async () => {
        try {
            const data = await apiRequest(API.conversations, { method: "GET" });
            const conversations = Array.isArray(data.conversations) ? data.conversations : [];
            renderConversationHistory(conversations);
            return conversations;
        } catch (error) {
            console.error("LOAD CONVERSATION LIST ERROR:", error);
            renderEmptyHistory("Gagal memuat riwayat percakapan.");
            return [];
        } finally {
            isHistoryLoading = false; historyRefreshPromise = null;
            if (historyRefreshRequested) {
                historyRefreshRequested = false;
                Promise.resolve().then(() => { if (currentUser && !isLoggingOut) refreshConversationList(); });
            }
        }
    })();
    return historyRefreshPromise;
}

function updateActiveHistoryItem() {
    if (!historyList) return;
    const items = historyList.querySelectorAll(".history-item");
    items.forEach(item => {
        const id = item.dataset.conversationId;
        const active = currentConversationId && String(id) === String(currentConversationId);
        item.classList.toggle("active", Boolean(active));
    });
}

function showDeleteAccountError(msg) {
    if (!deleteAccountError) return;
    if (!msg) { deleteAccountError.style.display = "none"; deleteAccountError.textContent = ""; return; }
    deleteAccountError.textContent = msg;
    deleteAccountError.style.display = "block";
}

function validateDeleteAccountForm() {
    if (!confirmDeleteAccountButton) return;
    const confirmOk = deleteConfirmInput && deleteConfirmInput.value.trim() === "HAPUS";
    const passOk = deletePasswordInput && deletePasswordInput.value.length >= 1;
    const otpOk = deleteOtpInput && /^\d{6}$/.test(deleteOtpInput.value.trim());
    confirmDeleteAccountButton.disabled = !(confirmOk && passOk && otpOk) || isDeletingAccount;
}

function resetDeleteAccountForm() {
    if (deleteAccountForm) deleteAccountForm.reset();
    showDeleteAccountError("");
    if (deleteOtpHint) deleteOtpHint.textContent = "Klik Kirim OTP, kode akan dikirim ke email terdaftar Anda.";
    if (requestDeleteOtpButton) { requestDeleteOtpButton.disabled = false; requestDeleteOtpButton.textContent = "Kirim OTP"; }
    if (deleteOtpCountdown) { clearInterval(deleteOtpCountdown); deleteOtpCountdown = null; }
    isDeletingAccount = false;
    validateDeleteAccountForm();
}

function openSettings() {
    if (!settingsModal) return;
    clearAwayTimer();
    if (currentUser) updateUserInterface(currentUser);
    settingsModal.style.display = "flex";
    if (settingsOverlay) settingsOverlay.style.display = "block";
    document.body.classList.add("settings-open");
    closeSidebar();
}

function closeSettings() {
    if (settingsModal) settingsModal.style.display = "none";
    if (settingsOverlay) settingsOverlay.style.display = "none";
    document.body.classList.remove("settings-open");
}

function openDeleteAccount() {
    closeSettings();
    resetDeleteAccountForm();
    clearAwayTimer();
    if (!deleteAccountModal) return;
    deleteAccountModal.style.display = "flex";
    if (deleteAccountOverlay) deleteAccountOverlay.style.display = "block";
    document.body.classList.add("settings-open");
    if (deleteConfirmInput) deleteConfirmInput.focus();
}

function closeDeleteAccount() {
    if (deleteAccountModal) deleteAccountModal.style.display = "none";
    if (deleteAccountOverlay) deleteAccountOverlay.style.display = "none";
    document.body.classList.remove("settings-open");
    resetDeleteAccountForm();
}

function startDeleteOtpCountdown() {
    if (deleteOtpCountdown) clearInterval(deleteOtpCountdown);
    deleteOtpSecondsLeft = 60;
    if (requestDeleteOtpButton) { requestDeleteOtpButton.disabled = true; requestDeleteOtpButton.textContent = `Kirim ulang (${deleteOtpSecondsLeft}s)`; }
    deleteOtpCountdown = setInterval(() => {
        deleteOtpSecondsLeft -= 1;
        if (deleteOtpSecondsLeft <= 0) {
            clearInterval(deleteOtpCountdown);
            deleteOtpCountdown = null;
            if (requestDeleteOtpButton) { requestDeleteOtpButton.disabled = false; requestDeleteOtpButton.textContent = "Kirim Ulang OTP"; }
            if (deleteOtpHint) deleteOtpHint.textContent = "Kode baru bisa diminta lagi.";
            return;
        }
        if (requestDeleteOtpButton) requestDeleteOtpButton.textContent = `Kirim ulang (${deleteOtpSecondsLeft}s)`;
    }, 1000);
}

async function requestDeleteOtp() {
    if (!requestDeleteOtpButton || requestDeleteOtpButton.disabled) return;
    showDeleteAccountError("");
    requestDeleteOtpButton.disabled = true;
    requestDeleteOtpButton.textContent = "Mengirim...";
    try {
        const data = await apiRequest(API.requestDeleteOtp, { method: "POST", body: JSON.stringify({}) });
        if (deleteOtpHint) deleteOtpHint.textContent = data.message || "Kode OTP sudah dikirim ke email Anda. Cek inbox / spam.";
        if (deleteOtpInput) deleteOtpInput.focus();
        startDeleteOtpCountdown();
    } catch (error) {
        console.error("REQUEST DELETE OTP ERROR:", error);
        showDeleteAccountError(error.message);
        if (requestDeleteOtpButton) { requestDeleteOtpButton.disabled = false; requestDeleteOtpButton.textContent = "Kirim OTP"; }
    }
}

async function handleDeleteAccount(event) {
    if (event) event.preventDefault();
    if (isDeletingAccount) return;
    showDeleteAccountError("");
    const confirmText = deleteConfirmInput ? deleteConfirmInput.value.trim() : "";
    const password = deletePasswordInput ? deletePasswordInput.value : "";
    const otp = deleteOtpInput ? deleteOtpInput.value.trim() : "";
    if (confirmText !== "HAPUS") { showDeleteAccountError("Ketik HAPUS dengan huruf besar untuk konfirmasi."); return; }
    if (!password) { showDeleteAccountError("Password wajib diisi."); return; }
    if (!/^\d{6}$/.test(otp)) { showDeleteAccountError("Kode OTP harus 6 digit angka."); return; }
    const finalConfirm = confirm("PERINGATAN TERAKHIR: Akun dan semua chat Anda akan dihapus PERMANEN dan tidak bisa dikembalikan. Lanjutkan?");
    if (!finalConfirm) return;
    isDeletingAccount = true;
    validateDeleteAccountForm();
    if (confirmDeleteAccountButton) confirmDeleteAccountButton.textContent = "Menghapus...";
    try {
        const data = await apiRequest(API.deleteAccount, { method: "POST", body: JSON.stringify({ confirm_text: confirmText, password: password, otp: otp }) });
        alert(data.message || "Akun berhasil dihapus permanen.");
        if (currentStorageKey) { try { localStorage.removeItem(currentStorageKey); } catch (error) { console.error("LOCAL STORAGE ERROR:", error); } }
        currentConversationId = null; currentUser = null; currentStorageKey = null;
        isLoggingOut = true;
        window.location.replace("/login");
    } catch (error) {
        console.error("DELETE ACCOUNT ERROR:", error);
        showDeleteAccountError(error.message);
        isDeletingAccount = false;
        if (confirmDeleteAccountButton) confirmDeleteAccountButton.textContent = "Hapus Akun Permanen";
        validateDeleteAccountForm();
    }
}

function initializeSettings() {
    if (settingsButton) settingsButton.addEventListener("click", openSettings);
    if (closeSettingsButton) closeSettingsButton.addEventListener("click", closeSettings);
    if (settingsOverlay) settingsOverlay.addEventListener("click", closeSettings);
    if (openDeleteAccountButton) openDeleteAccountButton.addEventListener("click", openDeleteAccount);
    if (closeDeleteAccountButton) closeDeleteAccountButton.addEventListener("click", closeDeleteAccount);
    if (cancelDeleteAccountButton) cancelDeleteAccountButton.addEventListener("click", closeDeleteAccount);
    if (deleteAccountOverlay) deleteAccountOverlay.addEventListener("click", closeDeleteAccount);
    if (requestDeleteOtpButton) requestDeleteOtpButton.addEventListener("click", requestDeleteOtp);
    if (deleteAccountForm) deleteAccountForm.addEventListener("submit", handleDeleteAccount);
    if (deleteConfirmInput) deleteConfirmInput.addEventListener("input", validateDeleteAccountForm);
    if (deletePasswordInput) deletePasswordInput.addEventListener("input", validateDeleteAccountForm);
    if (deleteOtpInput) {
        deleteOtpInput.addEventListener("input", () => {
            deleteOtpInput.value = deleteOtpInput.value.replace(/[^0-9]/g, "").slice(0, 6);
            validateDeleteAccountForm();
        });
    }
    validateDeleteAccountForm();
}

async function sendMessage(customMessage = null) {
    if (isLoading || isLoggingOut) return;
    if (!messageInput && customMessage === null) return;
    const message = (customMessage !== null ? String(customMessage) : messageInput.value).trim();
    if (!message) { if (messageInput) messageInput.focus(); return; }
    if (message.length > MAX_MESSAGE_LENGTH) { addMessage("ai", `Pesan terlalu panjang. Maksimal ${MAX_MESSAGE_LENGTH} karakter.`); return; }
    if (!currentUser) { addMessage("ai", "Sesi pengguna tidak ditemukan. Silakan login kembali."); return; }
    hideWelcomeScreen();
    addMessage("user", message);
    if (messageInput) { messageInput.value = ""; messageInput.style.height = "30px"; }
    setLoading(true); showTyping();
    currentChatController = new AbortController();
    try {
        const payload = { message, conversation_id: currentConversationId };
        const data = await apiRequest(API.chat, { method: "POST", body: JSON.stringify(payload), signal: currentChatController.signal });
        const answer = data.reply;
        if (typeof answer !== "string" || !answer.trim()) throw new Error("April GPT memberikan jawaban kosong.");
        if (data.conversation_id) saveCurrentConversationId(data.conversation_id);
        removeTyping(); addMessage("ai", answer);
        updateActiveHistoryItem(); await refreshConversationList();
    } catch (error) {
        removeTyping();
        if (error.name === "AbortError") {
            addMessage("ai", "Jawaban dihentikan atas permintaan Anda. Silakan tanyakan kembali jika ingin melanjutkan.");
        } else {
            console.error("APRIL GPT ERROR:", error);
            addMessage("ai", `**Terjadi kesalahan.**\n\n${error.message}`);
        }
    } finally {
        currentChatController = null; setLoading(false);
        if (messageInput && !isLoggingOut) messageInput.focus();
    }
}

if (sendButton) sendButton.addEventListener("click", () => { sendMessage(); });

if (messageInput) {
    messageInput.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendMessage(); }
    });
    messageInput.addEventListener("input", () => {
        messageInput.style.height = "auto";
        messageInput.style.height = Math.min(messageInput.scrollHeight, 150) + "px";
    });
}

document.querySelectorAll(".suggestion-card").forEach(button => {
    button.addEventListener("click", () => {
        const prompt = button.dataset.prompt;
        if (prompt) sendMessage(prompt);
    });
});

function resetChatInterface() {
    stopSpeaking();
    if (messages) messages.innerHTML = "";
    removeTyping(); showWelcomeScreen();
    if (messageInput) { messageInput.value = ""; messageInput.style.height = "30px"; messageInput.focus(); }
}

function createNewChat() {
    if (isLoading || isLoggingOut) return;
    stopSpeaking();
    saveCurrentConversationId(null);
    resetChatInterface(); updateActiveHistoryItem(); closeSidebar();
}

if (newChatButton) newChatButton.addEventListener("click", createNewChat);

async function deleteConversationById(conversationId) {
    if (isLoading || isLoggingOut) return;
    if (conversationId === undefined || conversationId === null) return;
    const confirmation = confirm("Apakah kamu yakin ingin menghapus percakapan ini secara permanen?");
    if (!confirmation) return;
    try {
        await apiRequest(`${API.conversations}/${encodeURIComponent(conversationId)}`, { method: "DELETE" });
        if (currentConversationId && String(currentConversationId) === String(conversationId)) {
            saveCurrentConversationId(null); resetChatInterface();
        }
        await refreshConversationList();
    } catch (error) {
        console.error("DELETE CONVERSATION ERROR:", error);
        alert("Gagal menghapus percakapan: " + error.message);
    }
}

function renderConversationMessages(conversationMessages) {
    if (!messages) return;
    stopSpeaking();
    messages.innerHTML = "";
    if (!Array.isArray(conversationMessages) || conversationMessages.length === 0) { showWelcomeScreen(); return; }
    hideWelcomeScreen();
    conversationMessages.forEach(item => {
        if (!item || typeof item.content !== "string") return;
        let role = "ai";
        if (item.role === "user") role = "user";
        else if (item.role === "model" || item.role === "assistant" || item.role === "ai") role = "ai";
        else return;
        addMessage(role, item.content, item.created_at || null);
    });
}

async function loadConversation(conversationId) {
    if (isLoading || isLoggingOut) return;
    if (conversationId === undefined || conversationId === null) return;
    try {
        const data = await apiRequest(`${API.conversations}/${encodeURIComponent(conversationId)}`, { method: "GET" });
        const conversationMessages = Array.isArray(data.messages) ? data.messages : [];
        saveCurrentConversationId(conversationId);
        renderConversationMessages(conversationMessages);
        updateActiveHistoryItem(); closeSidebar();
    } catch (error) {
        console.error("LOAD CONVERSATION ERROR:", error);
        alert("Gagal membuka percakapan: " + error.message);
        await refreshConversationList();
    }
}

async function restoreConversation() {
    const storedId = getStoredConversationId();
    if (!storedId) { currentConversationId = null; showWelcomeScreen(); return; }
    try {
        const data = await apiRequest(`${API.conversations}/${encodeURIComponent(storedId)}`, { method: "GET" });
        saveCurrentConversationId(storedId);
        renderConversationMessages(data.messages);
        updateActiveHistoryItem();
    } catch (error) {
        console.error("RESTORE CONVERSATION ERROR:", error);
        saveCurrentConversationId(null); resetChatInterface();
    }
}

function openSidebar() {
    if (!sidebar) return;
    sidebar.classList.add("active"); sidebar.classList.add("show");
    if (mobileOverlay) { mobileOverlay.classList.add("active"); mobileOverlay.classList.add("show"); }
    document.body.classList.add("sidebar-open");
}

function closeSidebar() {
    if (sidebar) { sidebar.classList.remove("active"); sidebar.classList.remove("show"); }
    if (mobileOverlay) { mobileOverlay.classList.remove("active"); mobileOverlay.classList.remove("show"); }
    document.body.classList.remove("sidebar-open");
}

if (openSidebarButton) openSidebarButton.addEventListener("click", openSidebar);
if (closeSidebarButton) closeSidebarButton.addEventListener("click", closeSidebar);
if (mobileOverlay) mobileOverlay.addEventListener("click", closeSidebar);

function updateConnectionStatus(connected) {
    if (!connectionStatus) return;
    const statusText = connectionStatus.querySelector("span:last-child");
    const statusDot = connectionStatus.querySelector(".status-dot");
    if (statusText) statusText.textContent = connected ? "Connected" : "Disconnected";
    if (statusDot) statusDot.style.background = connected ? "#27e69a" : "#ff5c5c";
}

async function checkSystemStatus() {
    try {
        const response = await fetch(API.status, { method: "GET", credentials: "same-origin" });
        if (!response.ok) throw new Error("Backend tidak merespons.");
        const data = await readResponseData(response);
        const connected = data.success === true && data.ai_connected === true;
        updateConnectionStatus(connected);
    } catch (error) { updateConnectionStatus(false); console.error("SYSTEM STATUS ERROR:", error); }
}

document.addEventListener("keydown", event => { if (event.key === "Escape") { closeSettings(); closeDeleteAccount(); closeSidebar(); } });
window.addEventListener("resize", () => { if (window.innerWidth > 550) closeSidebar(); });
document.querySelectorAll('a[href="#"]').forEach(link => { link.addEventListener("click", event => { event.preventDefault(); }); });

async function initializeAprilGPT() {
    if (initializationStarted) return;
    initializationStarted = true;
    initializeProfessorMode();
    initializeStopButton();
    initializeAwayLogout();
    initializeSettings();
    if (window.innerWidth <= 550) closeSidebar();
    try { await loadCurrentUser(); }
    catch (error) { console.error("APRIL GPT: USER SESSION UNAVAILABLE.", error); window.location.replace("/login"); return; }
    checkSystemStatus();
    await refreshConversationList();
    await restoreConversation();
    updateActiveHistoryItem();
    if (messageInput) messageInput.focus();
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initializeAprilGPT, { once: true });
} else {
    initializeAprilGPT();
}
