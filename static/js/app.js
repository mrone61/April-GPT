/* =====================================================
   1. APRIL GPT - ULTIMATE PROFESSOR
   app.js - FULL VERSION - FINAL CLEAN
   - Dark Only (tanpa Mode Terang)
   - Tanpa MODE PROFESOR di sidebar (peran hanya di kolom pesan)
   - Tanpa tombol Hapus Percakapan di sidebar (hapus via Riwayat)
   - CSRF Protection
   - Auto Logout Pindah Tab 1 Menit
   - Professor Mode via Chip di Welcome
   - Stop Generation
   - Typing Indicator
   - Copy Response
===================================================== */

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

const currentUsernameElement =
    document.getElementById("currentUsername");

const userAvatarElement =
    document.getElementById("userAvatar");

const logoutButton =
    document.getElementById("logoutButton");

// === ELEMEN DARI index.html BARU - HANYA YANG MASIH ADA ===
const stopButton = document.getElementById("stopButton");
const typingIndicatorEl = document.getElementById("typingIndicator");
const activeRoleBar = document.getElementById("activeRoleBar");
const activeRoleName = document.getElementById("activeRoleName");
const clearRoleBtn = document.getElementById("clearRoleBtn");

/* =====================================================
   2. APPLICATION CONFIGURATION
===================================================== */

const API = {
    chat: "/api/chat",
    status: "/api/status",
    me: "/api/me",
    logout: "/logout",
    conversations: "/api/conversations"
};

const STORAGE_PREFIX =
    "april_gpt_current_conversation_user_";

const MAX_MESSAGE_LENGTH = 8000;

const MUTATING_METHODS = [
    "POST",
    "PUT",
    "PATCH",
    "DELETE"
];

// Auto logout ketika pindah tab / aplikasi lain
const AWAY_LOGOUT_MS = 60 * 1000; // 1 menit

/* =====================================================
   3. APPLICATION STATE
===================================================== */

let currentConversationId = null;

let currentUser = null;

let currentStorageKey = null;

let isLoading = false;

let isHistoryLoading = false;

let historyRefreshRequested = false;

let historyRefreshPromise = null;

let isLoggingOut = false;

let initializationStarted = false;

// State untuk auto logout pindah tab
let awayTimer = null;
let awayStartTime = 0;

// State untuk Professor Mode - hanya dari chip di kolom pesan
let activeProfessorRole = null;
let activeProfessorPrompt = "";

// State untuk Stop Generation
let currentChatController = null;

/* =====================================================
   4. MARKDOWN CONFIGURATION
===================================================== */

if (window.marked) {
    marked.setOptions({
        gfm: true,
        breaks: true
    });
}

/* =====================================================
   5. CSRF SECURITY
===================================================== */

function getCSRFToken() {
    const csrfMeta = document.querySelector(
        'meta[name="csrf-token"]'
    );
    if (csrfMeta) {
        const token = csrfMeta.getAttribute("content");
        if (token && token.trim()) {
            return token.trim();
        }
    }
    const csrfInput = document.querySelector(
        'input[name="csrf_token"]'
    );
    if (csrfInput && csrfInput.value) {
        return csrfInput.value.trim();
    }
    return "";
}

function updateCSRFToken(token) {
    if (
        !token ||
        typeof token !== "string"
    ) {
        return;
    }
    const csrfMeta = document.querySelector(
        'meta[name="csrf-token"]'
    );
    if (csrfMeta) {
        csrfMeta.setAttribute("content", token);
    }
}

/* =====================================================
   6. API RESPONSE HANDLER
===================================================== */

async function readResponseData(response) {
    const contentType =
        response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
        try {
            return await response.json();
        } catch (error) {
            throw new Error(
                "Server mengirim JSON yang tidak valid."
            );
        }
    }
    const text = await response.text();
    if (!text) {
        return {};
    }
    return {
        message: text.slice(0, 500)
    };
}

/* =====================================================
   7. API HELPER - SUPPORT ABORT / STOP
===================================================== */

async function apiRequest(url, options = {}) {
    const method = (
        options.method || "GET"
    ).toUpperCase();

    const headers = new Headers(
        options.headers || {}
    );

    if (
        options.body &&
        typeof options.body === "string" &&
        !headers.has("Content-Type")
    ) {
        headers.set(
            "Content-Type",
            "application/json"
        );
    }

    if (MUTATING_METHODS.includes(method)) {
        const csrfToken = getCSRFToken();
        if (!csrfToken) {
            throw new Error(
                "Token keamanan tidak ditemukan. Silakan muat ulang halaman."
            );
        }
        headers.set(
            "X-CSRF-Token",
            csrfToken
        );
    }

    let response;

    try {
        response = await fetch(url, {
            ...options,
            method,
            headers,
            credentials: "same-origin"
        });
    } catch (error) {
        if (error.name === "AbortError") {
            throw error;
        }
        throw new Error(
            "Tidak dapat terhubung ke server April GPT. Periksa koneksi Flask."
        );
    }

    if (response.status === 401) {
        window.location.replace("/login");
        throw new Error(
            "Sesi login berakhir. Silakan login kembali."
        );
    }

    const data = await readResponseData(response);

    if (response.status === 403) {
        throw new Error(
            data.error ||
            data.message ||
            "Permintaan ditolak. Token keamanan tidak valid atau kedaluwarsa. Muat ulang halaman."
        );
    }

    if (!response.ok) {
        throw new Error(
            data.error ||
            data.message ||
            `Server mengalami kesalahan HTTP ${response.status}.`
        );
    }

    if (data.success === false) {
        throw new Error(
            data.error ||
            data.message ||
            "Permintaan gagal diproses oleh server."
        );
    }

    return data;
}

/* =====================================================
   8. USER AUTHENTICATION
===================================================== */

async function loadCurrentUser() {
    const data = await apiRequest(API.me, {
        method: "GET"
    });

    if (
        !data.user ||
        data.user.id === undefined ||
        data.user.id === null
    ) {
        throw new Error(
            "Informasi akun tidak ditemukan."
        );
    }

    currentUser = data.user;

    currentStorageKey =
        STORAGE_PREFIX + String(currentUser.id);

    updateUserInterface(currentUser);

    console.log(
        "APRIL GPT: User authenticated.",
        currentUser.username
    );

    return currentUser;
}

/* =====================================================
   9. UPDATE USER INTERFACE
===================================================== */

function updateUserInterface(user) {
    if (!user) return;

    const username = user.username || "User";

    if (currentUsernameElement) {
        currentUsernameElement.textContent = username;
    }

    if (userAvatarElement) {
        userAvatarElement.textContent =
            username.charAt(0).toUpperCase();
    }

    document.querySelectorAll(
        "[data-current-username]"
    ).forEach(element => {
        element.textContent = username;
    });
}

/* =====================================================
   10. LOGOUT
===================================================== */

async function logoutUser() {
    if (isLoggingOut) return;

    const confirmationMessage = isLoading
        ? "April GPT masih memproses pesan. Tetap logout?"
        : "Apakah kamu yakin ingin logout dari April GPT?";

    if (!confirm(confirmationMessage)) {
        return;
    }

    const csrfToken = getCSRFToken();

    if (!csrfToken) {
        alert(
            "Token keamanan tidak ditemukan. Muat ulang halaman sebelum logout."
        );
        return;
    }

    isLoggingOut = true;

    if (logoutButton) {
        logoutButton.disabled = true;
    }

    try {
        const headers = new Headers();
        headers.set(
            "Content-Type",
            "application/x-www-form-urlencoded"
        );
        headers.set(
            "X-CSRF-Token",
            csrfToken
        );

        const response = await fetch(API.logout, {
            method: "POST",
            headers,
            body: new URLSearchParams({
                csrf_token: csrfToken
            }),
            credentials: "same-origin",
            redirect: "follow"
        });

        if (!response.ok) {
            const data = await readResponseData(response);
            throw new Error(
                data.error ||
                data.message ||
                "Logout gagal diproses."
            );
        }

        if (currentStorageKey) {
            try {
                localStorage.removeItem(
                    currentStorageKey
                );
            } catch (error) {
                console.error(
                    "LOCAL STORAGE ERROR:",
                    error
                );
            }
        }

        currentConversationId = null;
        currentUser = null;
        currentStorageKey = null;

        window.location.replace("/login");

    } catch (error) {
        console.error(
            "LOGOUT ERROR:",
            error
        );
        alert(
            "Gagal logout: " + error.message
        );
        isLoggingOut = false;
        if (logoutButton) {
            logoutButton.disabled = false;
        }
    }
}

if (logoutButton) {
    logoutButton.addEventListener(
        "click",
        logoutUser
    );
}

/* =====================================================
   10b. AUTO LOGOUT - PINDAH TAB / APLIKASI 1 MENIT
   - Masih di tab April GPT (ngetik / diam) = TIDAK logout
   - Pindah tab / minimize / buka aplikasi lain > 1 menit = LOGOUT
   - Balik sebelum 1 menit = Batal logout
===================================================== */

function clearAwayTimer() {
    if (awayTimer) {
        clearTimeout(awayTimer);
        awayTimer = null;
    }
}

function startAwayTimer() {
    if (isLoggingOut) return;
    if (awayTimer) return;

    awayStartTime = Date.now();
    console.log("APRIL GPT: User meninggalkan tab, timer 1 menit jalan...");

    awayTimer = setTimeout(() => {
        autoLogoutAway();
    }, AWAY_LOGOUT_MS);
}

function stopAwayTimer() {
    if (!awayTimer) return;
    const awayDuration = Math.round((Date.now() - awayStartTime) / 1000);
    console.log(`APRIL GPT: User kembali setelah ${awayDuration} detik, batal auto logout.`);
    clearAwayTimer();
}

async function autoLogoutAway() {
    if (isLoggingOut) return;
    if (!document.hidden && document.hasFocus()) {
        clearAwayTimer();
        return;
    }

    isLoggingOut = true;
    clearAwayTimer();
    console.log("APRIL GPT: User pergi > 1 menit, auto logout...");

    const csrfToken = getCSRFToken();

    try {
        if (csrfToken) {
            const headers = new Headers();
            headers.set("Content-Type", "application/x-www-form-urlencoded");
            headers.set("X-CSRF-Token", csrfToken);
            await fetch(API.logout, {
                method: "POST",
                headers,
                body: new URLSearchParams({ csrf_token: csrfToken }),
                credentials: "same-origin",
                keepalive: true
            });
        }
    } catch (error) {
        console.warn("AUTO LOGOUT REQUEST ERROR:", error);
    }

    if (currentStorageKey) {
        try {
            localStorage.removeItem(currentStorageKey);
        } catch (error) {
            console.error("LOCAL STORAGE ERROR:", error);
        }
    }

    currentConversationId = null;
    currentUser = null;
    currentStorageKey = null;

    window.location.replace("/login");
}

function initializeAwayLogout() {
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
            startAwayTimer();
        } else {
            stopAwayTimer();
        }
    });

    window.addEventListener("blur", () => {
        startAwayTimer();
    });

    window.addEventListener("focus", () => {
        stopAwayTimer();
    });

    window.addEventListener("pageshow", () => {
        stopAwayTimer();
    });

    console.log("APRIL GPT: Auto logout pindah tab 1 menit aktif.");
}

/* =====================================================
   10c. PROFESSOR MODE - HANYA DARI CHIP DI KOLOM PESAN
   Klik Dokter / Pengacara / Dosen di welcome ->
   isi input + tampilkan pil tengah Mode: Pengacara
===================================================== */

function getRoleNameFromPrompt(prompt) {
    if (!prompt) return "Profesor Universal";
    const lower = prompt.toLowerCase();
    if (lower.includes("dokter")) return "Dokter";
    if (lower.includes("pengacara") || lower.includes("hukum")) return "Pengacara";
    if (lower.includes("dosen")) return "Dosen";
    if (lower.includes("programmer")) return "Programmer";
    if (lower.includes("bisnis") || lower.includes("konsultan bisnis")) return "Bisnis";
    if (lower.includes("guru")) return "Guru";
    return "Profesor Universal";
}

function showRoleBar() {
    if (!activeRoleBar) return;
    // CSS baru: pil kecil rata tengah di bawah kolom chat
    activeRoleBar.style.display = "flex";
}

function hideRoleBar() {
    if (!activeRoleBar) return;
    activeRoleBar.style.display = "none";
}

function setProfessorRole(prompt) {
    if (!prompt) return;
    activeProfessorPrompt = prompt;
    activeProfessorRole = getRoleNameFromPrompt(prompt);

    if (activeRoleName) {
        activeRoleName.textContent = activeProfessorRole;
    }
    showRoleBar();

    if (messageInput) {
        messageInput.value = prompt;
        messageInput.focus();
        messageInput.style.height = "auto";
        messageInput.style.height = Math.min(messageInput.scrollHeight, 150) + "px";
        const len = messageInput.value.length;
        try {
            messageInput.setSelectionRange(len, len);
        } catch (e) {}
    }
    if (window.innerWidth <= 550) {
        closeSidebar();
    }
    console.log("APRIL GPT: Professor Mode aktif -", activeProfessorRole);
}

function clearProfessorRole() {
    activeProfessorRole = null;
    activeProfessorPrompt = "";
    hideRoleBar();
    if (messageInput) {
        messageInput.value = "";
        messageInput.style.height = "30px";
        messageInput.focus();
    }
}

function initializeProfessorMode() {
    // HANYA chip di welcome / kolom pesan, bukan lagi tombol sidebar
    document.querySelectorAll(".professor-chip").forEach(btn => {
        btn.addEventListener("click", () => {
            const prompt = btn.dataset.prompt;
            if (prompt) setProfessorRole(prompt);
        });
    });

    if (clearRoleBtn) {
        clearRoleBtn.addEventListener("click", clearProfessorRole);
    }
}

/* =====================================================
   10d. STOP GENERATION
===================================================== */

function showStopButton() {
    if (stopButton) stopButton.style.display = "inline-flex";
}

function hideStopButton() {
    if (stopButton) stopButton.style.display = "none";
}

function initializeStopButton() {
    if (!stopButton) return;
    stopButton.addEventListener("click", () => {
        if (currentChatController) {
            currentChatController.abort();
            console.log("APRIL GPT: User menghentikan jawaban.");
        }
    });
}

/* =====================================================
   11. CONVERSATION STORAGE
===================================================== */

function saveCurrentConversationId(id) {
    currentConversationId = id || null;
    if (!currentStorageKey) return;
    try {
        if (currentConversationId) {
            localStorage.setItem(
                currentStorageKey,
                String(currentConversationId)
            );
        } else {
            localStorage.removeItem(
                currentStorageKey
            );
        }
    } catch (error) {
        console.error(
            "GAGAL MENYIMPAN CONVERSATION ID:",
            error
        );
    }
}

function getStoredConversationId() {
    if (!currentStorageKey) {
        return null;
    }
    try {
        return localStorage.getItem(
            currentStorageKey
        );
    } catch (error) {
        console.error(
            "GAGAL MEMBACA CONVERSATION ID:",
            error
        );
        return null;
    }
}

/* =====================================================
   12. RENDER MARKDOWN
===================================================== */

function renderMarkdown(content) {
    if (
        !window.marked ||
        !window.DOMPurify
    ) {
        return null;
    }
    try {
        const rawHTML = marked.parse(
            String(content)
        );
        return DOMPurify.sanitize(rawHTML, {
            USE_PROFILES: {
                html: true
            }
        });
    } catch (error) {
        console.error(
            "MARKDOWN RENDERING ERROR:",
            error
        );
        return null;
    }
}

/* =====================================================
   13. COPY TEXT FUNCTION
===================================================== */

async function copyText(text) {
    try {
        if (
            navigator.clipboard &&
            window.isSecureContext
        ) {
            await navigator.clipboard.writeText(
                String(text)
            );
            return true;
        }
    } catch (error) {
        console.warn(
            "Clipboard API unavailable:",
            error
        );
    }

    const temporaryInput =
        document.createElement("textarea");
    temporaryInput.value = String(text);
    temporaryInput.style.position = "fixed";
    temporaryInput.style.left = "-9999px";
    temporaryInput.style.top = "0";
    document.body.appendChild(temporaryInput);
    temporaryInput.focus();
    temporaryInput.select();

    let success = false;

    try {
        success = document.execCommand("copy");
    } catch (error) {
        console.error(
            "COPY FALLBACK ERROR:",
            error
        );
    }

    temporaryInput.remove();
    return success;
}

/* =====================================================
   14. CODE COPY BUTTONS
===================================================== */

function addCodeButtons(container) {
    if (!container) return;
    const codeBlocks = container.querySelectorAll("pre");
    codeBlocks.forEach(block => {
        if (
            block.parentElement &&
            block.parentElement.classList.contains("code-container")
        ) {
            return;
        }
        const wrapper = document.createElement("div");
        wrapper.className = "code-container";
        block.parentNode.insertBefore(
            wrapper,
            block
        );
        wrapper.appendChild(block);

        const button = document.createElement("button");
        button.type = "button";
        button.className = "code-copy-button";
        button.innerHTML = `
            <i class="fa-regular fa-copy"></i>
            Copy
        `;
        button.addEventListener("click", async () => {
            const code = block.querySelector("code");
            if (!code) return;
            const success = await copyText(
                code.textContent
            );
            button.innerHTML = success
                ? '<i class="fa-solid fa-check"></i> Copied'
                : "Copy failed";
            setTimeout(() => {
                button.innerHTML = `
                    <i class="fa-regular fa-copy"></i>
                    Copy
                `;
            }, 1500);
        });
        wrapper.appendChild(button);
    });
}

/* =====================================================
   15. SCROLL TO BOTTOM
===================================================== */

function scrollToBottom() {
    const chatContainer =
        document.getElementById("chatContainer");
    if (!chatContainer) return;
    chatContainer.scrollTo({
        top: chatContainer.scrollHeight,
        behavior: "smooth"
    });
}

/* =====================================================
   16. MESSAGE TIME FORMAT
===================================================== */

function getCurrentTime() {
    return new Date().toLocaleTimeString("id-ID", {
        hour: "2-digit",
        minute: "2-digit"
    });
}

function formatMessageTime(dateValue) {
    if (!dateValue) {
        return getCurrentTime();
    }
    const date = new Date(dateValue);
    if (Number.isNaN(date.getTime())) {
        return getCurrentTime();
    }
    return date.toLocaleTimeString("id-ID", {
        hour: "2-digit",
        minute: "2-digit"
    });
}

/* =====================================================
   17. CREATE MESSAGE
===================================================== */

function addMessage(role, content, createdAt = null) {
    if (!messages) return null;

    const message = document.createElement("div");
    message.className = `message ${role}`;

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    const avatarIcon = document.createElement("i");
    avatarIcon.className = role === "user"
        ? "fa-solid fa-user"
        : "fa-solid fa-graduation-cap";
    avatar.appendChild(avatarIcon);

    const messageContent = document.createElement("div");
    messageContent.className = "message-content";

    const messageHeader = document.createElement("div");
    messageHeader.className = "message-name";
    const name = document.createElement("span");
    name.textContent = role === "user"
        ? "You"
        : "April GPT";
    const time = document.createElement("small");
    time.textContent = formatMessageTime(createdAt);
    messageHeader.appendChild(name);
    messageHeader.appendChild(time);

    const text = document.createElement("div");
    text.className = "message-text";

    if (role === "ai") {
        const formattedContent = renderMarkdown(content);
        if (formattedContent !== null) {
            text.innerHTML = formattedContent;
            addCodeButtons(text);
        } else {
            text.textContent = content;
        }
    } else {
        text.textContent = content;
    }

    messageContent.appendChild(messageHeader);
    messageContent.appendChild(text);

    if (role === "ai") {
        const actions = document.createElement("div");
        actions.className = "message-actions";
        const copyButton = document.createElement("button");
        copyButton.type = "button";
        copyButton.innerHTML = `
            <i class="fa-regular fa-copy"></i>
            Copy response
        `;
        copyButton.addEventListener("click", async () => {
            const success = await copyText(content);
            copyButton.innerHTML = success
                ? '<i class="fa-solid fa-check"></i> Copied'
                : "Copy failed";
            setTimeout(() => {
                copyButton.innerHTML = `
                    <i class="fa-regular fa-copy"></i>
                    Copy response
                `;
            }, 1500);
        });
        actions.appendChild(copyButton);
        messageContent.appendChild(actions);
    }

    message.appendChild(avatar);
    message.appendChild(messageContent);
    messages.appendChild(message);
    scrollToBottom();
    return message;
}

/* =====================================================
   18. TYPING INDICATOR
   Pakai elemen yang sudah ada di index.html
===================================================== */

function showTyping() {
    if (typingIndicatorEl) {
        typingIndicatorEl.style.display = "flex";
        scrollToBottom();
        return;
    }
    if (
        document.getElementById("typingIndicator") ||
        !messages
    ) {
        return;
    }
    const typing = document.createElement("div");
    typing.className = "message ai";
    typing.id = "typingIndicator";
    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    const icon = document.createElement("i");
    icon.className = "fa-solid fa-graduation-cap";
    avatar.appendChild(icon);
    const content = document.createElement("div");
    content.className = "message-content";
    const header = document.createElement("div");
    header.className = "message-name";
    const name = document.createElement("span");
    name.textContent = "April GPT";
    const status = document.createElement("small");
    status.textContent = "Thinking...";
    header.appendChild(name);
    header.appendChild(status);
    const indicator = document.createElement("div");
    indicator.className = "typing-indicator";
    for (let i = 0; i < 3; i++) {
        const dot = document.createElement("span");
        indicator.appendChild(dot);
    }
    content.appendChild(header);
    content.appendChild(indicator);
    typing.appendChild(avatar);
    typing.appendChild(content);
    messages.appendChild(typing);
    scrollToBottom();
}

/* =====================================================
   19. REMOVE TYPING INDICATOR
===================================================== */

function removeTyping() {
    if (typingIndicatorEl) {
        typingIndicatorEl.style.display = "none";
    }
    const typing =
        document.getElementById("typingIndicator");
    if (typing && typing !== typingIndicatorEl) {
        typing.remove();
    }
}

/* =====================================================
   20. LOADING STATE
===================================================== */

function setLoading(state) {
    isLoading = Boolean(state);

    if (sendButton) {
        sendButton.disabled = isLoading;
        sendButton.innerHTML = isLoading
            ? '<i class="fa-solid fa-spinner fa-spin"></i>'
            : '<i class="fa-solid fa-arrow-up"></i>';
        sendButton.title = isLoading
            ? "April GPT is thinking..."
            : "Send message";
    }

    if (messageInput) {
        messageInput.disabled = isLoggingOut;
    }

    if (isLoading) {
        showStopButton();
    } else {
        hideStopButton();
    }
}

/* =====================================================
   21. SHOW / HIDE WELCOME SCREEN
===================================================== */

function showWelcomeScreen() {
    if (welcomeScreen) {
        welcomeScreen.style.display = "flex";
    }
}

function hideWelcomeScreen() {
    if (welcomeScreen) {
        welcomeScreen.style.display = "none";
    }
}

/* =====================================================
   22. HISTORY DATE FORMAT
===================================================== */

function formatHistoryDate(dateValue) {
    if (!dateValue) return "";
    const date = new Date(dateValue);
    if (Number.isNaN(date.getTime())) return "";
    const now = new Date();
    const isToday =
        date.getDate() === now.getDate() &&
        date.getMonth() === now.getMonth() &&
        date.getFullYear() === now.getFullYear();
    if (isToday) {
        return date.toLocaleTimeString("id-ID", {
            hour: "2-digit",
            minute: "2-digit"
        });
    }
    return date.toLocaleDateString("id-ID", {
        day: "numeric",
        month: "short",
        year: date.getFullYear() === now.getFullYear()
            ? undefined
            : "numeric"
    });
}

/* =====================================================
   23. RENDER EMPTY HISTORY
===================================================== */

function renderEmptyHistory(
    message = "Belum ada percakapan."
) {
    if (!historyList) return;
    historyList.innerHTML = "";
    const empty = document.createElement("div");
    empty.className = "empty-history";
    empty.id = "emptyHistory";
    const icon = document.createElement("i");
    icon.className = "fa-regular fa-clock";
    const paragraph = document.createElement("p");
    paragraph.textContent = message;
    empty.appendChild(icon);
    empty.appendChild(paragraph);
    historyList.appendChild(empty);
}

/* =====================================================
   24. RENDER CONVERSATION HISTORY
===================================================== */

function renderConversationHistory(conversations) {
    if (!historyList) return;
    historyList.innerHTML = "";

    if (
        !Array.isArray(conversations) ||
        conversations.length === 0
    ) {
        renderEmptyHistory();
        return;
    }

    conversations.forEach(conversation => {
        if (
            !conversation ||
            conversation.id === undefined ||
            conversation.id === null
        ) {
            return;
        }

        const item = document.createElement("div");
        item.className = "history-item";
        item.dataset.conversationId =
            String(conversation.id);

        if (
            currentConversationId &&
            String(conversation.id) ===
            String(currentConversationId)
        ) {
            item.classList.add("active");
        }

        const openButton = document.createElement("button");
        openButton.type = "button";
        openButton.className = "history-open-button";
        openButton.title =
            conversation.title || "Percakapan";
        const icon = document.createElement("i");
        icon.className = "fa-regular fa-message";
        const textWrapper = document.createElement("div");
        textWrapper.className = "history-text";
        const title = document.createElement("span");
        title.className = "history-title";
        title.textContent =
            conversation.title || "Percakapan baru";
        const date = document.createElement("small");
        date.className = "history-date";
        date.textContent = formatHistoryDate(
            conversation.updated_at ||
            conversation.created_at
        );
        textWrapper.appendChild(title);
        textWrapper.appendChild(date);
        openButton.appendChild(icon);
        openButton.appendChild(textWrapper);

        // HAPUS MANUAL LEWAT TONG SAMPAH DI RIWAYAT - INI SATU-SATUNYA CARA HAPUS
        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "history-delete-button";
        deleteButton.title = "Hapus percakapan";
        deleteButton.setAttribute(
            "aria-label",
            "Hapus percakapan"
        );
        deleteButton.innerHTML = `
            <i class="fa-regular fa-trash-can"></i>
        `;

        openButton.addEventListener("click", () => {
            loadConversation(conversation.id);
        });

        deleteButton.addEventListener("click", event => {
            event.stopPropagation();
            deleteConversationById(conversation.id);
        });

        item.appendChild(openButton);
        item.appendChild(deleteButton);
        historyList.appendChild(item);
    });
}

/* =====================================================
   25. LOAD CONVERSATION LIST FROM SQLITE
===================================================== */

async function refreshConversationList() {
    if (!historyList || !currentUser) {
        return [];
    }
    if (isHistoryLoading) {
        historyRefreshRequested = true;
        return historyRefreshPromise || [];
    }

    isHistoryLoading = true;

    historyRefreshPromise = (async () => {
        try {
            const data = await apiRequest(
                API.conversations,
                {
                    method: "GET"
                }
            );
            const conversations =
                Array.isArray(data.conversations)
                    ? data.conversations
                    : [];
            renderConversationHistory(conversations);
            console.log(
                "APRIL GPT: Conversation history updated.",
                conversations.length
            );
            return conversations;
        } catch (error) {
            console.error(
                "LOAD CONVERSATION LIST ERROR:",
                error
            );
            renderEmptyHistory(
                "Gagal memuat riwayat percakapan."
            );
            return [];
        } finally {
            isHistoryLoading = false;
            historyRefreshPromise = null;
            if (historyRefreshRequested) {
                historyRefreshRequested = false;
                Promise.resolve().then(() => {
                    if (currentUser && !isLoggingOut) {
                        refreshConversationList();
                    }
                });
            }
        }
    })();

    return historyRefreshPromise;
}

/* =====================================================
   26. UPDATE ACTIVE HISTORY ITEM
===================================================== */

function updateActiveHistoryItem() {
    if (!historyList) return;
    const items = historyList.querySelectorAll(
        ".history-item"
    );
    items.forEach(item => {
        const id = item.dataset.conversationId;
        const active =
            currentConversationId &&
            String(id) === String(currentConversationId);
        item.classList.toggle(
            "active",
            Boolean(active)
        );
    });
}

/* =====================================================
   27. SEND MESSAGE TO FLASK API - SUPPORT STOP
===================================================== */

async function sendMessage(customMessage = null) {
    if (isLoading || isLoggingOut) return;

    if (
        !messageInput &&
        customMessage === null
    ) {
        return;
    }

    const message = (
        customMessage !== null
            ? String(customMessage)
            : messageInput.value
    ).trim();

    if (!message) {
        if (messageInput) {
            messageInput.focus();
        }
        return;
    }

    if (message.length > MAX_MESSAGE_LENGTH) {
        addMessage(
            "ai",
            `Pesan terlalu panjang. Maksimal ${MAX_MESSAGE_LENGTH} karakter.`
        );
        return;
    }

    if (!currentUser) {
        addMessage(
            "ai",
            "Sesi pengguna tidak ditemukan. Silakan login kembali."
        );
        return;
    }

    hideWelcomeScreen();
    addMessage("user", message);

    if (messageInput) {
        messageInput.value = "";
        messageInput.style.height = "30px";
    }

    setLoading(true);
    showTyping();

    const startTime = performance.now();
    currentChatController = new AbortController();

    try {
        const payload = {
            message,
            conversation_id: currentConversationId
        };

        const data = await apiRequest(
            API.chat,
            {
                method: "POST",
                body: JSON.stringify(payload),
                signal: currentChatController.signal
            }
        );

        const answer = data.reply;

        if (
            typeof answer !== "string" ||
            !answer.trim()
        ) {
            throw new Error(
                "April GPT memberikan jawaban kosong."
            );
        }

        if (data.conversation_id) {
            saveCurrentConversationId(
                data.conversation_id
            );
        }

        removeTyping();
        addMessage("ai", answer);
        updateActiveHistoryItem();
        await refreshConversationList();

        const elapsed = (
            performance.now() - startTime
        ) / 1000;

        console.log(
            `%c APRIL GPT RESPONSE: ${elapsed.toFixed(2)} SECONDS `,
            "background:#27e69a;color:#080b0f;padding:8px;font-weight:bold;"
        );

        if (data.model) {
            console.log(
                "APRIL GPT MODEL:",
                data.model
            );
        }

        if (data.response_time) {
            console.log(
                "SERVER RESPONSE TIME:",
                data.response_time
            );
        }

    } catch (error) {
        removeTyping();
        if (error.name === "AbortError") {
            addMessage(
                "ai",
                "Jawaban dihentikan atas permintaan Anda. Silakan tanyakan kembali jika ingin melanjutkan."
            );
            console.log("APRIL GPT: Jawaban dihentikan user.");
        } else {
            console.error(
                "APRIL GPT ERROR:",
                error
            );
            addMessage(
                "ai",
                `**Terjadi kesalahan.**\n\n${error.message}`
            );
        }
    } finally {
        currentChatController = null;
        setLoading(false);
        if (
            messageInput &&
            !isLoggingOut
        ) {
            messageInput.focus();
        }
    }
}

/* =====================================================
   28. SEND BUTTON EVENT
===================================================== */

if (sendButton) {
    sendButton.addEventListener("click", () => {
        sendMessage();
    });
}

/* =====================================================
   29. ENTER TO SEND
===================================================== */

if (messageInput) {
    messageInput.addEventListener("keydown", event => {
        if (
            event.key === "Enter" &&
            !event.shiftKey
        ) {
            event.preventDefault();
            sendMessage();
        }
    });
}

/* =====================================================
   30. AUTO RESIZE TEXTAREA
===================================================== */

if (messageInput) {
    messageInput.addEventListener("input", () => {
        messageInput.style.height = "auto";
        messageInput.style.height =
            Math.min(
                messageInput.scrollHeight,
                150
            ) + "px";
    });
}

/* =====================================================
   31. SUGGESTION CARDS - SUPPORT PERAN
===================================================== */

document.querySelectorAll(
    ".suggestion-card"
).forEach(button => {
    button.addEventListener("click", () => {
        const prompt = button.dataset.prompt;
        if (prompt) {
            const lower = prompt.toLowerCase();
            if (lower.includes("dokter") || lower.includes("pengacara") || lower.includes("skripsi")) {
                activeProfessorPrompt = prompt;
                activeProfessorRole = getRoleNameFromPrompt(prompt);
                if (activeRoleName) activeRoleName.textContent = activeProfessorRole;
                showRoleBar();
            }
            sendMessage(prompt);
        }
    });
});

/* =====================================================
   32. RESET CHAT INTERFACE
===================================================== */

function resetChatInterface() {
    if (messages) {
        messages.innerHTML = "";
    }
    removeTyping();
    showWelcomeScreen();
    if (messageInput) {
        messageInput.value = "";
        messageInput.style.height = "30px";
        messageInput.focus();
    }
}

/* =====================================================
   33. NEW CONVERSATION
===================================================== */

function createNewChat() {
    if (isLoading || isLoggingOut) return;
    saveCurrentConversationId(null);
    resetChatInterface();
    updateActiveHistoryItem();
    closeSidebar();
    console.log(
        "APRIL GPT: New conversation created."
    );
}

if (newChatButton) {
    newChatButton.addEventListener(
        "click",
        createNewChat
    );
}

/* =====================================================
   34. DELETE CONVERSATION FROM DATABASE - VIA RIWAYAT
===================================================== */

async function deleteConversationById(conversationId) {
    if (isLoading || isLoggingOut) return;
    if (
        conversationId === undefined ||
        conversationId === null
    ) {
        return;
    }
    const confirmation = confirm(
        "Apakah kamu yakin ingin menghapus percakapan ini secara permanen?"
    );
    if (!confirmation) return;

    try {
        await apiRequest(
            `${API.conversations}/${encodeURIComponent(conversationId)}`,
            {
                method: "DELETE"
            }
        );
        if (
            currentConversationId &&
            String(currentConversationId) ===
            String(conversationId)
        ) {
            saveCurrentConversationId(null);
            resetChatInterface();
        }
        await refreshConversationList();
        console.log(
            "APRIL GPT: Conversation deleted from SQLite.",
            conversationId
        );
    } catch (error) {
        console.error(
            "DELETE CONVERSATION ERROR:",
            error
        );
        alert(
            "Gagal menghapus percakapan: " + error.message
        );
    }
}

/* =====================================================
   35. CONVERSATION MESSAGE RENDERER
===================================================== */

function renderConversationMessages(conversationMessages) {
    if (!messages) return;
    messages.innerHTML = "";
    if (
        !Array.isArray(conversationMessages) ||
        conversationMessages.length === 0
    ) {
        showWelcomeScreen();
        return;
    }
    hideWelcomeScreen();
    conversationMessages.forEach(item => {
        if (!item || typeof item.content !== "string") {
            return;
        }
        let role = "ai";
        if (item.role === "user") {
            role = "user";
        } else if (
            item.role === "model" ||
            item.role === "assistant" ||
            item.role === "ai"
        ) {
            role = "ai";
        } else {
            return;
        }
        addMessage(
            role,
            item.content,
            item.created_at || null
        );
    });
}

/* =====================================================
   36. LOAD SELECTED CONVERSATION
===================================================== */

async function loadConversation(conversationId) {
    if (isLoading || isLoggingOut) return;
    if (
        conversationId === undefined ||
        conversationId === null
    ) {
        return;
    }
    try {
        const data = await apiRequest(
            `${API.conversations}/${encodeURIComponent(conversationId)}`,
            {
                method: "GET"
            }
        );
        const conversationMessages =
            Array.isArray(data.messages)
                ? data.messages
                : [];
        saveCurrentConversationId(conversationId);
        renderConversationMessages(
            conversationMessages
        );
        updateActiveHistoryItem();
        closeSidebar();
        console.log(
            "APRIL GPT: Conversation loaded.",
            conversationId
        );
    } catch (error) {
        console.error(
            "LOAD CONVERSATION ERROR:",
            error
        );
        alert(
            "Gagal membuka percakapan: " + error.message
        );
        await refreshConversationList();
    }
}

/* =====================================================
   37. RESTORE PREVIOUS CONVERSATION
===================================================== */

async function restoreConversation() {
    const storedId = getStoredConversationId();
    if (!storedId) {
        currentConversationId = null;
        showWelcomeScreen();
        return;
    }
    try {
        const data = await apiRequest(
            `${API.conversations}/${encodeURIComponent(storedId)}`,
            {
                method: "GET"
            }
        );
        saveCurrentConversationId(storedId);
        renderConversationMessages(
            data.messages
        );
        updateActiveHistoryItem();
        console.log(
            "APRIL GPT: Previous conversation restored."
        );
    } catch (error) {
        console.error(
            "RESTORE CONVERSATION ERROR:",
            error
        );
        saveCurrentConversationId(null);
        resetChatInterface();
    }
}

/* =====================================================
   38. MOBILE SIDEBAR - BERSIH
===================================================== */

function openSidebar() {
    if (!sidebar) return;
    sidebar.classList.add("active");
    sidebar.classList.add("show");
    if (mobileOverlay) {
        mobileOverlay.classList.add("active");
        mobileOverlay.classList.add("show");
    }
    document.body.classList.add("sidebar-open");
}

function closeSidebar() {
    if (sidebar) {
        sidebar.classList.remove("active");
        sidebar.classList.remove("show");
    }
    if (mobileOverlay) {
        mobileOverlay.classList.remove("active");
        mobileOverlay.classList.remove("show");
    }
    document.body.classList.remove("sidebar-open");
}

if (openSidebarButton) {
    openSidebarButton.addEventListener(
        "click",
        openSidebar
    );
}

if (closeSidebarButton) {
    closeSidebarButton.addEventListener(
        "click",
        closeSidebar
    );
}

if (mobileOverlay) {
    mobileOverlay.addEventListener(
        "click",
        closeSidebar
    );
}

/* =====================================================
   39. CONNECTION STATUS
===================================================== */

function updateConnectionStatus(connected) {
    if (!connectionStatus) return;
    const statusText = connectionStatus.querySelector(
        "span:last-child"
    );
    const statusDot = connectionStatus.querySelector(
        ".status-dot"
    );
    if (statusText) {
        statusText.textContent = connected
            ? "Connected"
            : "Disconnected";
    }
    if (statusDot) {
        statusDot.style.background = connected
            ? "#27e69a"
            : "#ff5c5c";
    }
}

/* =====================================================
   40. CHECK BACKEND STATUS
===================================================== */

async function checkSystemStatus() {
    try {
        const response = await fetch(API.status, {
            method: "GET",
            credentials: "same-origin"
        });
        if (!response.ok) {
            throw new Error(
                "Backend tidak merespons."
            );
        }
        const data = await readResponseData(response);
        const connected =
            data.success === true &&
            data.ai_connected === true;
        updateConnectionStatus(connected);
        console.log(
            "APRIL GPT SYSTEM STATUS:",
            data
        );
    } catch (error) {
        updateConnectionStatus(false);
        console.error(
            "SYSTEM STATUS ERROR:",
            error
        );
    }
}

/* =====================================================
   41. KEYBOARD NAVIGATION
===================================================== */

document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
        closeSidebar();
    }
});

/* =====================================================
   42. HANDLE WINDOW RESIZE
===================================================== */

window.addEventListener("resize", () => {
    if (window.innerWidth > 550) {
        closeSidebar();
    }
});

/* =====================================================
   43. PREVENT EMPTY LINK JUMP
===================================================== */

document.querySelectorAll(
    'a[href="#"]'
).forEach(link => {
    link.addEventListener("click", event => {
        event.preventDefault();
    });
});

/* =====================================================
   44. INITIALIZE APPLICATION - FINAL CLEAN
===================================================== */

async function initializeAprilGPT() {
    if (initializationStarted) return;
    initializationStarted = true;

    console.log(
        "%c APRIL GPT INITIALIZING - PROFESSOR MODE ",
        "background:#27e69a;color:#080b0f;padding:10px;font-weight:bold;"
    );

    // Hanya inisialisasi yang masih ada di index.html baru
    initializeProfessorMode();
    initializeStopButton();
    initializeAwayLogout();

    if (window.innerWidth <= 550) {
        closeSidebar();
    }

    try {
        await loadCurrentUser();
    } catch (error) {
        console.error(
            "APRIL GPT: USER SESSION UNAVAILABLE.",
            error
        );
        window.location.replace("/login");
        return;
    }

    checkSystemStatus();
    await refreshConversationList();
    await restoreConversation();
    updateActiveHistoryItem();

    if (messageInput) {
        messageInput.focus();
    }

    console.log(
        "%c APRIL GPT INITIALIZED - PROFESSOR MODE ACTIVE ",
        "background:#27e69a;color:#080b0f;padding:10px;font-weight:bold;"
    );
}

/* =====================================================
   45. DOM READY
===================================================== */

if (document.readyState === "loading") {
    document.addEventListener(
        "DOMContentLoaded",
        initializeAprilGPT,
        { once: true }
    );
} else {
    initializeAprilGPT();
        }
