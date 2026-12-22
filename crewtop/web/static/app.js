/* ==========================================================================
   crewtop — Local Web Control Panel Frontend (Vanilla JS, Zero Dependencies)
   ========================================================================== */
(function () {
  'use strict';

  // ------------------------------------------------------------------------
  // Safe Markdown Renderer (escapes HTML first, zero external dependencies)
  // ------------------------------------------------------------------------
  function escapeHtml(raw) {
    return String(raw == null ? '' : raw)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function isSafeUrl(url) {
    var trimmed = url.trim();
    return /^(?:https?:\/\/|mailto:|\/|#)/i.test(trimmed);
  }

  function renderInline(escapedText) {
    var inlineCodes = [];
    // 1. Protect inline code spans first so formatting inside code is untouched
    var text = escapedText.replace(/`([^`\n]+)`/g, function (_, code) {
      var idx = inlineCodes.length;
      inlineCodes.push('<code>' + code + '</code>');
      return '\u0000IC' + idx + '\u0000';
    });

    // 2. Links: [label](url) with strict URL scheme allowlist
    text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, function (_, label, url) {
      if (!isSafeUrl(url)) {
        return label;
      }
      var isExternal = /^https?:\/\//i.test(url);
      var attrs = isExternal ? ' target="_blank" rel="noopener noreferrer"' : '';
      return '<a href="' + url + '"' + attrs + '>' + label + '</a>';
    });

    // 3. Bold + Italic, Bold, Italic, Strikethrough
    text = text.replace(/\*\*\*([^*\n]+)\*\*\*/g, '<strong><em>$1</em></strong>');
    text = text.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    text = text.replace(/(^|[\s(])__([^_\n]+)__(?=[\s.,;:!?)}\]]|$)/g, '$1<strong>$2</strong>');
    text = text.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
    text = text.replace(/(^|[\s(])_([^_\n]+)_(?=[\s.,;:!?)}\]]|$)/g, '$1<em>$2</em>');
    text = text.replace(/~~([^~\n]+)~~/g, '<del>$1</del>');

    // 4. Restore inline code spans
    text = text.replace(/\u0000IC(\d+)\u0000/g, function (_, idx) {
      return inlineCodes[Number(idx)] || '';
    });

    return text;
  }

  function splitTableRow(line) {
    var trimmed = line.trim();
    if (trimmed.startsWith('|')) trimmed = trimmed.slice(1);
    if (trimmed.endsWith('|')) trimmed = trimmed.slice(0, -1);
    return trimmed.split('|').map(function (c) {
      return c.trim();
    });
  }

  function isTableSeparator(line) {
    var trimmed = line.trim();
    if (!trimmed || trimmed.indexOf('-') === -1) return false;
    var cells = splitTableRow(trimmed);
    if (!cells.length) return false;
    return cells.every(function (c) {
      return /^:?-{3,}:?$/.test(c);
    });
  }

  function parseTableAlignments(line) {
    return splitTableRow(line).map(function (c) {
      var left = c.startsWith(':');
      var right = c.endsWith(':');
      if (left && right) return 'center';
      if (right) return 'right';
      return 'left';
    });
  }

  function renderMarkdown(raw) {
    // Escape ALL HTML first so no untrusted markup can ever survive
    var escaped = escapeHtml(raw).replace(/\r\n?/g, '\n');

    // Extract fenced code blocks into placeholders
    var codeBlocks = [];
    escaped = escaped.replace(/```([a-zA-Z0-9_+-]*)[ \t]*\n([\s\S]*?)```/g, function (_, lang, code) {
      var idx = codeBlocks.length;
      var label = lang || 'code';
      var cleanCode = code.replace(/\n$/, '');
      codeBlocks.push(
        '<div class="md-code-block">' +
          '<div class="md-code-header">' +
            '<span class="md-code-lang">' + label + '</span>' +
            '<button type="button" class="md-copy-btn" aria-label="Copy code block">Copy</button>' +
          '</div>' +
          '<pre><code>' + cleanCode + '</code></pre>' +
        '</div>'
      );
      return '\n\u0000CB' + idx + '\u0000\n';
    });

    var lines = escaped.split('\n');
    var html = [];
    var i = 0;

    while (i < lines.length) {
      var line = lines[i];

      // Blank line
      if (/^\s*$/.test(line)) {
        i += 1;
        continue;
      }

      // Code block placeholder
      var cbMatch = line.trim().match(/^\u0000CB(\d+)\u0000$/);
      if (cbMatch) {
        html.push(codeBlocks[Number(cbMatch[1])] || '');
        i += 1;
        continue;
      }

      // Heading (# to ######)
      var headingMatch = line.match(/^(#{1,6})\s+(.+?)\s*#*$/);
      if (headingMatch) {
        var level = headingMatch[1].length;
        html.push('<h' + level + '>' + renderInline(headingMatch[2]) + '</h' + level + '>');
        i += 1;
        continue;
      }

      // Horizontal rule
      if (/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line)) {
        html.push('<hr>');
        i += 1;
        continue;
      }

      // Blockquote (escaped '>' -> '&gt;')
      if (/^\s*&gt;\s?/.test(line)) {
        var quoteLines = [];
        while (i < lines.length && /^\s*&gt;\s?/.test(lines[i])) {
          quoteLines.push(lines[i].replace(/^\s*&gt;\s?/, ''));
          i += 1;
        }
        html.push('<blockquote>' + quoteLines.map(renderInline).join('<br>') + '</blockquote>');
        continue;
      }

      // GFM Pipe Table
      if (line.indexOf('|') !== -1 && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
        var headers = splitTableRow(line);
        var aligns = parseTableAlignments(lines[i + 1]);
        i += 2;
        var bodyRows = [];
        while (i < lines.length && lines[i].trim() && lines[i].indexOf('|') !== -1 && !/^\u0000CB\d+\u0000$/.test(lines[i].trim())) {
          bodyRows.push(splitTableRow(lines[i]));
          i += 1;
        }
        var thead = '<thead><tr>' + headers.map(function (h, idx) {
          var align = aligns[idx] ? ' style="text-align:' + aligns[idx] + '"' : '';
          return '<th' + align + '>' + renderInline(h) + '</th>';
        }).join('') + '</tr></thead>';
        var tbody = '<tbody>' + bodyRows.map(function (row) {
          return '<tr>' + headers.map(function (_, idx) {
            var align = aligns[idx] ? ' style="text-align:' + aligns[idx] + '"' : '';
            return '<td' + align + '>' + renderInline(row[idx] || '') + '</td>';
          }).join('') + '</tr>';
        }).join('') + '</tbody>';
        html.push('<div class="md-table-wrap"><table>' + thead + tbody + '</table></div>');
        continue;
      }

      // Unordered list
      if (/^\s*[-*+]\s+/.test(line)) {
        var ulItems = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          ulItems.push('<li>' + renderInline(lines[i].replace(/^\s*[-*+]\s+/, '')) + '</li>');
          i += 1;
        }
        html.push('<ul>' + ulItems.join('') + '</ul>');
        continue;
      }

      // Ordered list
      if (/^\s*\d+\.\s+/.test(line)) {
        var olItems = [];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          olItems.push('<li>' + renderInline(lines[i].replace(/^\s*\d+\.\s+/, '')) + '</li>');
          i += 1;
        }
        html.push('<ol>' + olItems.join('') + '</ol>');
        continue;
      }

      // Paragraph
      var paraLines = [];
      while (
        i < lines.length &&
        !/^\s*$/.test(lines[i]) &&
        !/^\u0000CB\d+\u0000$/.test(lines[i].trim()) &&
        !/^(#{1,6})\s+/.test(lines[i]) &&
        !/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(lines[i]) &&
        !/^\s*&gt;\s?/.test(lines[i]) &&
        !/^\s*[-*+]\s+/.test(lines[i]) &&
        !/^\s*\d+\.\s+/.test(lines[i]) &&
        !(lines[i].indexOf('|') !== -1 && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
      ) {
        paraLines.push(renderInline(lines[i]));
        i += 1;
      }
      if (paraLines.length) {
        html.push('<p>' + paraLines.join('<br>') + '</p>');
      }
    }

    return html.join('');
  }

  var MD_CACHE_MAX = 1500;
  var mdCache = new Map();

  function renderMarkdownCached(raw) {
    var key = String(raw == null ? '' : raw);
    var hit = mdCache.get(key);
    if (hit !== undefined) return hit;
    var rendered = renderMarkdown(key);
    if (key.length <= 20000) {
      if (mdCache.size >= MD_CACHE_MAX) {
        mdCache.delete(mdCache.keys().next().value);
      }
      mdCache.set(key, rendered);
    }
    return rendered;
  }

  // ------------------------------------------------------------------------
  // Formatting & Normalization Helpers
  // ------------------------------------------------------------------------
  var VALID_STATUSES = ['working', 'idle', 'waiting', 'error', 'stopped'];

  function normalizeStatus(status) {
    var s = String(status || 'stopped').toLowerCase();
    return VALID_STATUSES.indexOf(s) !== -1 ? s : 'stopped';
  }

  function statusLabel(status) {
    return { working: 'Working', idle: 'Idle', waiting: 'Needs you', error: 'Error', stopped: 'Stopped' }[normalizeStatus(status)];
  }

  function normalizeRole(role) {
    var r = String(role || 'agent').toLowerCase();
    if (r === 'assistant') return 'agent';
    if (r === 'info' || r === 'system') return 'result';
    if (r === 'user' || r === 'agent' || r === 'tool' || r === 'result' || r === 'error') {
      return r;
    }
    return 'agent';
  }

  function totalTokens(tokens) {
    if (typeof tokens === 'number' && isFinite(tokens)) return Math.max(0, Math.round(tokens));
    if (tokens && typeof tokens === 'object') {
      return Object.keys(tokens).reduce(function (sum, key) {
        var val = Number(tokens[key]);
        return sum + (isFinite(val) ? val : 0);
      }, 0);
    }
    return 0;
  }

  function formatCompactNumber(num) {
    var n = Number(num) || 0;
    if (n >= 1e9) return (n / 1e9).toFixed(2).replace(/\.00$/, '') + 'B';
    if (n >= 1e6) return (n / 1e6).toFixed(2).replace(/\.00$/, '') + 'M';
    if (n >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, '') + 'K';
    return String(Math.round(n));
  }

  function formatCost(cost) {
    if (cost == null || !Number.isFinite(Number(cost))) return '-';
    var c = Number(cost);
    if (!isFinite(c) || c <= 0) return '$0.00';
    if (c < 0.01) return '$' + c.toFixed(4);
    return '$' + c.toFixed(2);
  }

  function formatBytes(bytes) {
    var b = Number(bytes);
    if (!isFinite(b) || b <= 0) return '0 B';
    var units = ['B', 'KB', 'MB', 'GB', 'TB'];
    var idx = 0;
    while (b >= 1024 && idx < units.length - 1) {
      b /= 1024;
      idx += 1;
    }
    return (idx === 0 ? Math.round(b) : b.toFixed(b >= 100 ? 0 : 1)) + ' ' + units[idx];
  }

  function formatTimestamp(ts) {
    if (ts == null || ts === '') return '';
    if (typeof ts === 'string' && /^\d{1,2}:\d{2}(:\d{2})?$/.test(ts.trim())) {
      return ts.trim();
    }
    var date;
    if (typeof ts === 'number') {
      // Distinguish seconds vs milliseconds
      date = new Date(ts > 1e11 ? ts : ts * 1000);
    } else {
      var parsedNum = Number(ts);
      if (isFinite(parsedNum) && String(ts).trim() !== '') {
        date = new Date(parsedNum > 1e11 ? parsedNum : parsedNum * 1000);
      } else {
        date = new Date(ts);
      }
    }
    if (isNaN(date.getTime())) return String(ts);
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function extractMessageText(msg) {
    if (typeof msg.text === 'string') return msg.text;
    if (msg.text != null) return String(msg.text);
    // Support structured tool messages gracefully if backend emits them
    var parts = [];
    if (msg.name) parts.push(String(msg.name));
    if (msg.input != null) {
      parts.push(typeof msg.input === 'string' ? msg.input : JSON.stringify(msg.input, null, 2));
    }
    if (msg.result != null) {
      parts.push(typeof msg.result === 'string' ? msg.result : JSON.stringify(msg.result, null, 2));
    }
    return parts.join('\n');
  }

  // ------------------------------------------------------------------------
  // Application State
  // ------------------------------------------------------------------------
  var state = {
    meta: { backends: {}, modes: {} },
    agents: new Map(),
    disconnected: false,
    selected: null,
    feeds: new Map(),
    feedMeta: new Map(),
    feedNodeMap: new Map(),
    sidebarNodes: new Map(),
    headerMetaKey: '',
    streamPending: new Map(),
    streamTimer: null,
    streamRaf: null,
    streamLastFlush: 0,
    unread: new Map(),
    usage: { tokens: 0, cost: 0, net_down: 0, net_up: 0, net_rate: 0 },
    manager: { available: false, name: 'manager', status: 'idle', tokens: 0, cost: 0, model: 'opus', mode: 'manual', backend: 'claude', cwd: '.' },
    filter: '',
    view: 'agents',
    stats: null,
    statsRevision: 0,
    statsLoading: false,
    statsUpdated: 0,
    statsSort: 'tokens',
    statsDescending: true,
    skills: null,
    skillsLoading: false,
    skillsRevision: 0,
    skillsQuery: '',
    skillsCwdTouched: false,
    workspace: null,
    workspaceSwitching: false,
    wsPicker: { loading: false, path: '', parent: null, dirs: [], drives: [], error: '', reqId: 0 },
    changesOpen: false,
    changes: null,
    changesLoading: false,
    changesError: '',
    changesRevision: 0,
    selectedDiffPath: null,
    diffLoading: false,
    diffData: null,
    diffError: '',
    diffReqId: 0,
    folderPicker: { open: false, loading: false, path: '', parent: null, dirs: [], drives: [], error: '', reqId: 0 },
    attachments: { composer: [], modal: [] },
    statusFilter: 'all',
    agentsLoaded: false,
    agentsError: false,
    metaLoaded: false,
    feedRequests: new Map(),
    followLatest: true,
    renderedFeed: null,
    creating: false,
    sending: new Set(),
    stopping: new Set(),
    removing: false,
    showStopped: false,
    unauthorized: false,
    ws: null,
    wsAttempt: 0,
    wsReconnectTimer: null,
    wsHasConnectedOnce: false,
    usageTimer: null,
    clockTimer: null,
    quotaTimer: null,
    pendingSendCount: 0,
    lastFocusedEl: null,
    pendingRemoveName: null,
    startedAt: Date.now()
  };

  // ------------------------------------------------------------------------
  // DOM References
  // ------------------------------------------------------------------------
  var dom = {
    sidebar: document.getElementById('sidebar'),
    sidebarToggle: document.getElementById('sidebar-toggle'),
    sidebarBackdrop: document.getElementById('sidebar-backdrop'),
    agentList: document.getElementById('agent-list'),
    sidebarEmpty: document.getElementById('sidebar-empty'),
    agentCount: document.getElementById('agent-count'),
    agentFilter: document.getElementById('agent-filter'),
    showStopped: document.getElementById('show-stopped'),
    statusFilter: document.getElementById('status-filter'),
    clearFilters: document.getElementById('clear-filters-btn'),
    moreBtn: document.getElementById('more-btn'),
    moreMenu: document.getElementById('more-menu'),
    officePanel: document.getElementById('office-panel'),
    commandModal: document.getElementById('command-modal'),
    commandInput: document.getElementById('command-input'),
    commandResults: document.getElementById('command-results'),
    shortcutsModal: document.getElementById('shortcuts-modal'),
    quotaModal: document.getElementById('quota-modal'),
    dashboardNotice: document.getElementById('dashboard-notice'),
    dashboardNoticeText: document.getElementById('dashboard-notice-text'),
    dashboardRetry: document.getElementById('dashboard-retry-btn'),

    wsStatus: document.getElementById('ws-status'),
    usageTokens: document.getElementById('usage-tokens'),
    usageCost: document.getElementById('usage-cost'),
    usageNet: document.getElementById('usage-net'),
    htopBars: document.getElementById('htop-bars'),
    htopAgents: document.getElementById('htop-agents'),
    htopUptime: document.getElementById('htop-uptime'),
    metricTokensChip: document.getElementById('metric-tokens-chip'),
    metricNetChip: document.getElementById('metric-net-chip'),

    themeToggle: document.getElementById('theme-toggle'),
    newAgentBtn: document.getElementById('new-agent-btn'),
    emptyNewAgentBtn: document.getElementById('empty-new-agent-btn'),
    stageNewAgentBtn: document.getElementById('stage-new-agent-btn'),

    managerSection: document.getElementById('manager-section'),
    managerDot: document.getElementById('manager-dot'),
    managerStatusBadge: document.getElementById('manager-status-badge'),
    managerUnread: document.getElementById('manager-unread'),
    managerTokens: document.getElementById('manager-tokens'),
    managerOpenBtn: document.getElementById('manager-open-btn'),

    emptyStage: document.getElementById('empty-stage'),
    agentStage: document.getElementById('agent-stage'),
    activeStatusDot: document.getElementById('active-status-dot'),
    activeAgentName: document.getElementById('active-agent-name'),
    activeStatusBadge: document.getElementById('active-status-badge'),
    activeBackendBadge: document.getElementById('active-backend-badge'),
    activeAgentMeta: document.getElementById('active-agent-meta'),
    activeAgentTask: document.getElementById('active-agent-task'),
    stopAgentBtn: document.getElementById('stop-agent-btn'),
    removeAgentBtn: document.getElementById('remove-agent-btn'),

    chatFeed: document.getElementById('chat-feed'),
    jumpLatestBtn: document.getElementById('jump-latest-btn'),
    composerForm: document.getElementById('composer-form'),
    composerDropzone: document.getElementById('composer-dropzone'),
    composerAttachments: document.getElementById('composer-attachments'),
    composerFileInput: document.getElementById('composer-file-input'),
    composerAttachBtn: document.getElementById('composer-attach-btn'),
    composerInput: document.getElementById('composer-input'),
    composerSendBtn: document.getElementById('composer-send-btn'),

    skillsView: document.getElementById('skills-view'),
    skillsRefresh: document.getElementById('skills-refresh'),
    skillsSearch: document.getElementById('skills-search'),
    skillsCwd: document.getElementById('skills-cwd'),
    skillsCwdApply: document.getElementById('skills-cwd-apply'),
    skillsSummary: document.getElementById('skills-summary'),
    skillsNotice: document.getElementById('skills-notice'),
    skillsGroups: document.getElementById('skills-groups'),

    workspaceBar: document.getElementById('workspace-bar'),
    workspaceName: document.getElementById('workspace-name'),
    workspaceBranch: document.getElementById('workspace-branch'),
    workspaceSwitchBtn: document.getElementById('workspace-switch-btn'),
    changesToggleBtn: document.getElementById('changes-toggle-btn'),
    changesCount: document.getElementById('changes-count'),
    changesPanel: document.getElementById('changes-panel'),
    changesRefreshBtn: document.getElementById('changes-refresh-btn'),
    changesCloseBtn: document.getElementById('changes-close-btn'),
    changesNotice: document.getElementById('changes-notice'),
    changesList: document.getElementById('changes-list'),
    changesDiffPane: document.getElementById('changes-diff-pane'),
    diffPath: document.getElementById('diff-path'),
    diffTrunc: document.getElementById('diff-trunc'),
    diffCloseBtn: document.getElementById('diff-close-btn'),
    changesDiffBody: document.getElementById('changes-diff-body'),

    workspaceModal: document.getElementById('workspace-modal'),
    wsSwitchError: document.getElementById('ws-switch-error'),
    wsSwitchForm: document.getElementById('ws-switch-form'),
    wsPathInput: document.getElementById('ws-path-input'),
    wsSwitchSubmit: document.getElementById('ws-switch-submit'),
    wsFpUpBtn: document.getElementById('ws-fp-up-btn'),
    wsFpBreadcrumb: document.getElementById('ws-fp-breadcrumb'),
    wsFpDrives: document.getElementById('ws-fp-drives'),
    wsFpRecent: document.getElementById('ws-fp-recent'),
    wsFpStatus: document.getElementById('ws-fp-status'),
    wsFpList: document.getElementById('ws-fp-list'),
    wsFpCurrent: document.getElementById('ws-fp-current'),
    wsFpUseBtn: document.getElementById('ws-fp-use-btn'),

    newAgentModal: document.getElementById('new-agent-modal'),
    newAgentForm: document.getElementById('new-agent-form'),
    newAgentError: document.getElementById('new-agent-error'),
    fieldName: document.getElementById('field-name'),
    fieldBackend: document.getElementById('field-backend'),
    fieldModel: document.getElementById('field-model'),
    fieldMode: document.getElementById('field-mode'),
    fieldCwd: document.getElementById('field-cwd'),
    cwdBrowseBtn: document.getElementById('cwd-browse-btn'),
    folderPicker: document.getElementById('folder-picker'),
    fpUpBtn: document.getElementById('fp-up-btn'),
    fpBreadcrumb: document.getElementById('fp-breadcrumb'),
    fpDrives: document.getElementById('fp-drives'),
    fpRecent: document.getElementById('fp-recent'),
    fpStatus: document.getElementById('fp-status'),
    fpList: document.getElementById('fp-list'),
    fpCurrent: document.getElementById('fp-current'),
    fpCloseBtn: document.getElementById('fp-close-btn'),
    fpUseBtn: document.getElementById('fp-use-btn'),
    modalDropzone: document.getElementById('modal-dropzone'),
    modalAttachments: document.getElementById('modal-attachments'),
    modalFileInput: document.getElementById('modal-file-input'),
    modalAttachBtn: document.getElementById('modal-attach-btn'),
    fieldTask: document.getElementById('field-task'),
    createAgentSubmit: document.getElementById('create-agent-submit'),

    confirmRemoveModal: document.getElementById('confirm-remove-modal'),
    confirmRemoveName: document.getElementById('confirm-remove-name'),
    confirmRemoveBtn: document.getElementById('confirm-remove-btn'),

    authOverlay: document.getElementById('auth-overlay'),
    authRetryBtn: document.getElementById('auth-retry-btn'),
    toastStack: document.getElementById('toast-stack')
  };

  // ------------------------------------------------------------------------
  // Theme Handling (respects prefers-color-scheme + manual toggle)
  // ------------------------------------------------------------------------
  var THEME_KEY = 'crewtop-theme';

  function getCurrentTheme() {
    return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
  }

  function applyTheme(theme, persist) {
    document.documentElement.setAttribute('data-theme', theme);
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, theme);
      } catch (_) {}
    }
    var next = theme === 'dark' ? 'light' : 'dark';
    dom.themeToggle.setAttribute('aria-label', 'Switch to ' + next + ' theme');
    dom.themeToggle.setAttribute('title', 'Switch to ' + next + ' theme');
    dom.themeToggle.querySelector('.menu-label').textContent = 'Switch to ' + next + ' theme';
  }

  function initTheme() {
    applyTheme(getCurrentTheme(), false);
    dom.themeToggle.addEventListener('click', function () {
      applyTheme(getCurrentTheme() === 'dark' ? 'light' : 'dark', true);
    });
  }

  // ------------------------------------------------------------------------
  // Toasts & 401 Auth Handling
  // ------------------------------------------------------------------------
  function showToast(message, tone) {
    var el = document.createElement('div');
    el.className = 'toast';
    if (tone) el.setAttribute('data-tone', tone);
    el.setAttribute('data-tone', tone || 'success');
    var content = document.createElement('span');
    content.textContent = message;
    el.appendChild(content);
    var dismiss = document.createElement('button');
    dismiss.type = 'button';
    dismiss.textContent = '×';
    dismiss.setAttribute('aria-label', 'Dismiss notification');
    dismiss.title = 'Dismiss notification';
    dismiss.addEventListener('click', function () { el.remove(); });
    el.appendChild(dismiss);
    var maxToasts = window.matchMedia && window.matchMedia('(max-width: 767px)').matches ? 1 : 2;
    while (dom.toastStack.children.length >= maxToasts) dom.toastStack.firstElementChild.remove();
    dom.toastStack.appendChild(el);
    if (tone !== 'error') {
      var timer;
      function expire() { timer = window.setTimeout(function () { el.remove(); }, 4500); }
      el.addEventListener('mouseenter', function () { window.clearTimeout(timer); });
      el.addEventListener('focusin', function () { window.clearTimeout(timer); });
      el.addEventListener('mouseleave', expire);
      el.addEventListener('focusout', expire);
      expire();
    }
  }

  function showUnauthorized() {
    state.unauthorized = true;
    dom.authOverlay.hidden = false;
    syncOverlayAccess();
    stopBackgroundLoops();
    dom.authRetryBtn.focus();
  }

  function hideUnauthorized() {
    state.unauthorized = false;
    dom.authOverlay.hidden = true;
    syncOverlayAccess();
  }

  // ------------------------------------------------------------------------
  // API Client
  // ------------------------------------------------------------------------
  function AuthError() {
    this.name = 'AuthError';
    this.message = 'Unauthorized';
  }
  AuthError.prototype = Object.create(Error.prototype);

  async function apiFetch(path, options) {
    if (state.disconnected && options && options.method && options.method !== 'GET') {
      throw new Error('Disconnected. Wait for the workspace to reconnect.');
    }
    var opts = Object.assign({ credentials: 'same-origin' }, options || {});
    opts.headers = Object.assign({}, opts.headers || {});
    if (opts.body !== undefined && typeof opts.body !== 'string') {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }

    var controller = new AbortController();
    opts.signal = controller.signal;
    var timeout = window.setTimeout(function () { controller.abort(); }, 20000);
    var res;
    try {
      res = await fetch(path, opts);
    } catch (err) {
      throw new Error(err.name === 'AbortError' ? 'The request timed out. Check the server connection and try again.' : 'Cannot reach the server. Check that crewtop is running and try again.');
    } finally {
      window.clearTimeout(timeout);
    }
    if (res.status === 401) {
      showUnauthorized();
      throw new AuthError();
    }

    var contentType = res.headers.get('content-type') || '';
    var data = null;
    if (res.status !== 204) {
      if (contentType.indexOf('application/json') !== -1) {
        try {
          data = await res.json();
        } catch (_) {
          data = null;
        }
      } else {
        data = await res.text();
      }
    }

    if (!res.ok) {
      var detail =
        (data && typeof data === 'object' && (data.detail || data.error || data.message)) ||
        (typeof data === 'string' && data.trim()) ||
        ('Request failed (' + res.status + ')');
      var err = new Error(String(detail));
      err.status = res.status;
      throw err;
    }

    return data;
  }

  // ------------------------------------------------------------------------
  // Rendering: Top Bar Usage & WS Pill
  // ------------------------------------------------------------------------
  function setWsPill(wsState, label) {
    dom.wsStatus.setAttribute('data-state', wsState);
    dom.wsStatus.setAttribute('aria-label', label + ' event stream');
    var labelEl = dom.wsStatus.querySelector('.ws-label');
    if (labelEl) labelEl.textContent = label;
    dom.wsStatus.title = wsState === 'open' ? 'Updates appear automatically while connected.' : 'Live updates are paused. Trying to reconnect to the server automatically.';
  }

  function renderUsage() {
    var u = state.usage || {};
    var tok = totalTokens(u.tokens);
    var down = Number(u.net_down) || 0;
    var up = Number(u.net_up) || 0;
    var rate = u.net_rate;

    dom.usageTokens.textContent = formatCompactNumber(tok);
    dom.metricTokensChip.title = 'Total tokens: ' + tok.toLocaleString();
    // Cost totals come only from stats, which retains removed agents and unknown costs.
    dom.usageCost.textContent = '-';
    if (state.stats) {
      dom.usageTokens.textContent = statsNumber(state.stats.totals && state.stats.totals.tokens);
      dom.usageCost.textContent = statsMoney(state.stats.totals && state.stats.totals.cost) + (partialCost(state.stats) ? ' (partial)' : '');
    }

    var netStr = '↓ ' + formatBytes(down) + ' · ↑ ' + formatBytes(up);
    if (typeof rate === 'number' && rate > 0) {
      netStr += ' (' + formatBytes(rate) + '/s)';
    } else if (typeof rate === 'string' && rate.trim()) {
      netStr += ' (' + rate.trim() + ')';
    }
    dom.usageNet.textContent = netStr;
    dom.metricNetChip.title = 'Network usage: ' + netStr;
  }

  // ------------------------------------------------------------------------
  // Rendering: Optional Manager Card
  // ------------------------------------------------------------------------
  var MANAGER_KEY = '__manager__';

  function knownNumber(value) { return typeof value === 'number' && Number.isFinite(value); }
  function statsNumber(value) { return knownNumber(value) ? value.toLocaleString() : '-'; }
  function statsMoney(value) { return knownNumber(value) ? formatCost(value) : '-'; }
  function partialCost(stats) {
    return (stats.agents || []).some(function (a) { return !knownNumber(a.cost); }) ||
      (stats.by_backend || []).some(function (b) { return !knownNumber(b.cost) && (!knownNumber(b.agents) || b.agents > 0); });
  }
  function statsDate(value) {
    if (value == null || value === '') return '-';
    var date = new Date(typeof value === 'number' ? value * 1000 : value);
    return Number.isFinite(date.getTime()) ? date.toLocaleString() : '-';
  }
  function setView(view, focus) {
    state.view = view === 'usage' ? 'usage' : (view === 'skills' ? 'skills' : 'agents');
    document.getElementById('usage-view').hidden = state.view !== 'usage';
    dom.skillsView.hidden = state.view !== 'skills';
    document.getElementById('conversation-view').hidden = state.view !== 'agents';
    document.getElementById('app-shell').setAttribute('data-view', state.view);
    document.querySelectorAll('[data-view]').forEach(function (button) {
      if (button.tagName !== 'BUTTON') return;
      if (button.getAttribute('data-view') === state.view) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    showTab('feed');
    syncBackgroundTimers();
    if (state.view === 'usage') {
      renderBars();
      tickClock();
      loadUsage().catch(function () {});
      if (state.stats) {
        renderStats();
        renderUsage();
      }
      if (!state.stats || Date.now() - state.statsUpdated > 10000) loadStats();
      if (focus) document.getElementById('usage-view').focus();
    } else if (state.view === 'skills') {
      if (!state.skillsCwdTouched) {
        var activeAgent = state.selected && state.selected !== MANAGER_KEY ? state.agents.get(state.selected) : null;
        dom.skillsCwd.value = (activeAgent && activeAgent.cwd) || (state.workspace && state.workspace.path) || '.';
      }
      if (!state.skills) loadSkills();
      if (focus) dom.skillsView.focus();
    }
  }
  function acceptStats(stats) {
    if (!stats || typeof stats !== 'object' || !stats.totals || !Array.isArray(stats.agents) || !Array.isArray(stats.by_backend) || !Array.isArray(stats.history)) throw new Error('Usage data is incomplete. Try refreshing.');
    state.stats = stats;
    var totals = stats.totals;
    document.getElementById('header-tokens').textContent = knownNumber(totals.tokens) ? formatCompactNumber(totals.tokens) : '\u2014';
    document.getElementById('header-cost').textContent = knownNumber(totals.cost)
      ? formatCost(totals.cost) + (partialCost(stats) ? ' (partial)' : '') : '\u2014';
    state.statsUpdated = Date.now();
    document.getElementById('stats-notice').hidden = true;
    document.getElementById('stats-content').hidden = false;
    if (state.view === 'usage') {
      renderStats();
      renderUsage();
    }
  }
  async function loadStats() {
    if (state.statsLoading || state.unauthorized) return;
    state.statsLoading = true;
    var revision = state.statsRevision;
    var notice = document.getElementById('stats-notice');
    var refresh = document.getElementById('stats-refresh');
    refresh.disabled = true;
    refresh.textContent = 'Refreshing…';
    document.getElementById('usage-view').setAttribute('aria-busy', 'true');
    if (!state.stats) { notice.hidden = false; notice.textContent = 'Loading usage…'; }
    try {
      var stats = await apiFetch('/api/stats');
      if (revision === state.statsRevision) acceptStats(stats);
    } catch (err) {
      if (!(err instanceof AuthError) && revision === state.statsRevision) {
        notice.hidden = false;
        notice.textContent = (state.stats ? 'Showing earlier data. ' : 'Could not load usage. ') + err.message + ' Select Refresh to try again.';
      }
    } finally {
      state.statsLoading = false;
      refresh.disabled = false;
      refresh.textContent = 'Refresh';
      document.getElementById('usage-view').setAttribute('aria-busy', 'false');
    }
  }
  function statsCard(label, value, note) {
    var card = document.createElement('div');
    card.className = 'stats-card';
    card.appendChild(procCell('stats-label', label));
    card.appendChild(procCell('stats-value', value));
    if (note) card.appendChild(procCell('field-hint', note));
    return card;
  }
  function renderStats() {
    var stats = state.stats;
    var totals = stats.totals;
    var cards = document.getElementById('stats-totals');
    cards.replaceChildren();
    cards.appendChild(statsCard('Total tokens', statsNumber(totals.tokens)));
    cards.appendChild(statsCard(partialCost(stats) ? 'Estimated cost · partial' : 'Estimated cost', statsMoney(totals.cost), partialCost(stats) ? 'Some agents do not report costs.' : 'Reported costs for this run.'));
    cards.appendChild(statsCard('Agents tracked', statsNumber(totals.agents)));
    cards.appendChild(statsCard('Working now', statsNumber(totals.working)));
    var backends = document.getElementById('stats-backends');
    backends.replaceChildren();
    var names = ['claude', 'agy', 'codex'];
    stats.by_backend.forEach(function (b) { if (!names.includes(b.backend)) names.push(b.backend); });
    names.forEach(function (name) {
      var backend = stats.by_backend.find(function (b) { return b.backend === name; });
      var card = document.createElement('article');
      card.className = 'stats-card';
      card.appendChild(procCell('backend-name', name));
      card.appendChild(procCell('stats-value', backend ? statsNumber(backend.tokens) : '-'));
      card.appendChild(procCell('field-hint', backend ? statsNumber(backend.agents) + (backend.agents === 1 ? ' agent · ' : ' agents · ') + statsMoney(backend.cost) + (stats.agents.some(function (a) { return a.backend === name && !knownNumber(a.cost); }) ? ' · cost partial or unavailable' : ' estimated') : 'No usage reported'));
      backends.appendChild(card);
    });
    renderStatsTable();
    renderStatsChart();
  }
  var statsColumns = [['name', 'Agent'], ['backend', 'Provider'], ['model', 'Model'], ['status', 'Status'], ['tokens', 'Tokens'], ['cost', 'Cost'], ['ctx_pct', 'Context'], ['turns', 'Turns'], ['active_seconds', 'Active time'], ['started_at', 'Started']];
  function renderStatsTable() {
    if (!state.stats) return;
    var head = document.getElementById('stats-columns');
    if (!head.children.length) statsColumns.forEach(function (col) {
      var th = document.createElement('th'); th.scope = 'col';
      var button = document.createElement('button'); button.type = 'button'; button.setAttribute('data-sort', col[0]); button.textContent = col[1];
      th.appendChild(button); head.appendChild(th);
    });
    Array.from(head.children).forEach(function (th, i) {
      var selected = statsColumns[i][0] === state.statsSort;
      th.setAttribute('aria-sort', selected ? (state.statsDescending ? 'descending' : 'ascending') : 'none');
      th.firstChild.textContent = statsColumns[i][1] + (selected ? (state.statsDescending ? ' ↓' : ' ↑') : '');
    });
    var rows = state.stats.agents.slice().sort(function (a, b) {
      var x = a[state.statsSort], y = b[state.statsSort];
      if (x == null || x === '' || (typeof x === 'number' && !Number.isFinite(x))) return y == null || y === '' ? 0 : 1;
      if (y == null || y === '' || (typeof y === 'number' && !Number.isFinite(y))) return -1;
      var order = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
      return order * (state.statsDescending ? -1 : 1);
    });
    var body = document.getElementById('stats-rows');
    var fragment = document.createDocumentFragment();
    rows.forEach(function (agent) {
      var tr = document.createElement('tr');
      statsColumns.forEach(function (col) {
        var key = col[0], value = agent[key];
        var td = document.createElement(key === 'name' ? 'th' : 'td');
        td.dataset.label = col[1];
        if (key === 'name') td.scope = 'row';
        if (key === 'ctx_pct' && knownNumber(value)) {
          var pct = Math.max(0, Math.min(100, value));
          td.appendChild(procCell('', value.toFixed(1) + '%'));
          var meter = document.createElement('meter'); meter.min = 0; meter.max = 100; meter.value = pct;
          meter.setAttribute('aria-label', 'Context used by ' + (agent.name || 'agent')); meter.textContent = pct + '%';
          td.appendChild(meter);
        } else if (key === 'cost') td.textContent = statsMoney(value);
        else if (key === 'active_seconds') td.textContent = knownNumber(value) ? fmtElapsed(value * 1000) : '-';
        else if (key === 'started_at') td.textContent = statsDate(value);
        else if (['tokens', 'turns', 'ctx_pct'].includes(key)) td.textContent = statsNumber(value);
        else td.textContent = value == null || value === '' ? '-' : key === 'status' ? statusLabel(value) : String(value);
        tr.appendChild(td);
      });
      fragment.appendChild(tr);
    });
    body.replaceChildren(fragment);
    document.getElementById('stats-empty').hidden = rows.length > 0;
  }
  function renderStatsChart() {
    var history = state.stats.history.slice(-360);
    var points = history.filter(function (p) { return knownNumber(p.ts) && knownNumber(p.tokens); }).sort(function (a, b) { return a.ts - b.ts; });
    var chart = document.getElementById('stats-chart'); chart.replaceChildren();
    var summary = document.getElementById('history-summary');
    summary.textContent = points.length ? 'Cumulative tokens, sampled when usage changes. ' + points.length + ' samples in this run.' : 'No token history yet. Start an agent to see usage over time.';
    var data = document.getElementById('history-data'); data.replaceChildren();
    history.forEach(function (p) {
      var tr = document.createElement('tr');
      [statsDate(p.ts), statsNumber(p.tokens), statsMoney(p.cost)].forEach(function (v) { var td = document.createElement('td'); td.textContent = v; tr.appendChild(td); });
      data.appendChild(tr);
    });
    if (!points.length) return;
    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    var width = Math.max(320, Math.min(960, chart.clientWidth || 720));
    var right = width - 16;
    svg.setAttribute('viewBox', '0 0 ' + width + ' 240'); svg.setAttribute('role', 'img'); svg.setAttribute('aria-labelledby', 'token-chart-title token-chart-desc');
    function add(tag, attrs, text) {
      var node = document.createElementNS(svg.namespaceURI, tag);
      Object.keys(attrs).forEach(function (key) { node.setAttribute(key, attrs[key]); });
      if (text != null) node.textContent = text;
      svg.appendChild(node); return node;
    }
    add('title', { id: 'token-chart-title' }, 'Tokens over time');
    add('desc', { id: 'token-chart-desc' }, 'From ' + statsNumber(points[0].tokens) + ' to ' + statsNumber(points[points.length - 1].tokens) + ' tokens. Exact values are in View chart data. Missing values are not drawn.');
    var min = points[0].ts, max = points[points.length - 1].ts;
    var ceiling = Math.max(1, ...points.map(function (p) { return p.tokens; }));
    function x(p) { return max === min ? (68 + right) / 2 : 68 + (p.ts - min) / (max - min) * (right - 68); }
    function y(p) { return 200 - p.tokens / ceiling * 176; }
    [0, .5, 1].forEach(function (fraction) {
      var yy = 200 - fraction * 176;
      add('line', { x1: 68, y1: yy, x2: right, y2: yy, class: 'chart-grid' });
      add('text', { x: 58, y: yy + 4, 'text-anchor': 'end', class: 'chart-label' }, formatCompactNumber(ceiling * fraction));
    });
    var previous = false, path = '';
    history.slice().sort(function (a, b) { return (a.ts || 0) - (b.ts || 0); }).forEach(function (p) {
      if (!knownNumber(p.ts) || !knownNumber(p.tokens)) { previous = false; return; }
      path += (previous ? ' L' : ' M') + x(p).toFixed(2) + ' ' + y(p).toFixed(2); previous = true;
    });
    add('path', { d: path, class: 'chart-line' });
    points.forEach(function (p) { var dot = add('circle', { cx: x(p), cy: y(p), r: 2.5, class: 'chart-point' }); var title = document.createElementNS(svg.namespaceURI, 'title'); title.textContent = statsDate(p.ts) + ': ' + statsNumber(p.tokens) + ' tokens'; dot.appendChild(title); });
    add('text', { x: 68, y: 228, class: 'chart-label' }, new Date(min * 1000).toLocaleTimeString());
    add('text', { x: right, y: 228, 'text-anchor': 'end', class: 'chart-label' }, new Date(max * 1000).toLocaleTimeString());
    chart.appendChild(svg);
  }

  function renderManager() {
    if (sceneActive) syncScene();
    if (!state.manager.available) {
      dom.managerSection.hidden = true;
      updateActionBar();
      return;
    }
    dom.managerSection.hidden = false;
    var status = normalizeStatus(state.manager.status);
    dom.managerStatusBadge.setAttribute('aria-live', 'polite');
    var isSelected = state.selected === MANAGER_KEY;
    var unread = state.unread.get(MANAGER_KEY) || 0;
    var tok = totalTokens(state.manager.tokens);

    dom.managerOpenBtn.classList.toggle('is-selected', isSelected);
    dom.managerOpenBtn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
    if (status === 'working' && dom.managerDot.dataset.status !== status && !state.disconnected) {
      ringOnce(dom.managerDot);
    }
    dom.managerDot.setAttribute('data-status', status);
    dom.managerStatusBadge.setAttribute('data-status', status);
    if (dom.managerStatusBadge.textContent !== statusLabel(status)) dom.managerStatusBadge.textContent = statusLabel(status);
    dom.managerTokens.textContent = formatCompactNumber(tok) + ' tok';
    var maximum = Array.from(state.agents.values()).reduce(function (max, agent) {
      return Math.max(max, totalTokens(agent.tokens));
    }, tok);
    var meter = dom.managerOpenBtn.querySelector('.token-meter');
    if (!meter) {
      dom.managerOpenBtn.appendChild(createTokenMeter(tok, maximum));
    } else {
      var fill = meter.querySelector('.token-meter-fill');
      if (fill) fill.style.width = (maximum > 0 ? Math.min(100, tok / maximum * 100) : 0) + '%';
    }
    if (unread > 0 && !isSelected) {
      dom.managerUnread.hidden = false;
      dom.managerUnread.textContent = unread > 99 ? '99+' : String(unread);
    } else {
      dom.managerUnread.hidden = true;
    }
    updateActionBar();
  }

  // ------------------------------------------------------------------------
  // Rendering: Sidebar Agent List
  // ------------------------------------------------------------------------
  function createTokenMeter(tokens, maximum) {
    var meter = document.createElement('span');
    meter.className = 'token-meter';
    // Relative activity, not a context-window limit: the server exposes totals only.
    meter.title = tokens.toLocaleString() + ' tokens; relative to the busiest agent';
    meter.setAttribute('aria-hidden', 'true');
    var fill = document.createElement('span');
    fill.className = 'token-meter-fill';
    fill.style.width = (maximum > 0 ? Math.min(100, tokens / maximum * 100) : 0) + '%';
    meter.appendChild(fill);
    return meter;
  }

  function fmtElapsed(ms) {
    var s = Math.max(0, Math.floor(ms / 1000));
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    return Math.floor(s / 3600) + ':' + p(Math.floor(s / 60) % 60) + ':' + p(s % 60);
  }
  function procCell(cls, text) {
    var el = document.createElement('span');
    el.className = cls;
    el.textContent = text;
    return el;
  }

  function renderBars() {
    var list = Array.from(state.agents.values()).filter(function (a) { return normalizeStatus(a.status) !== 'stopped'; });
    var signature = JSON.stringify([state.agentsLoaded, list.map(function (a) {
      return [a.name, a.status, totalTokens(a.tokens)];
    })]);
    if (dom.htopBars.signature === signature) return;
    dom.htopBars.signature = signature;
    var max = list.reduce(function (m, a) { return Math.max(m, totalTokens(a.tokens)); }, 0);
    dom.htopBars.textContent = '';
    if (!list.length) {
      dom.htopBars.appendChild(procCell('field-hint', state.agentsLoaded ? 'Usage appears here when agents start working.' : 'Loading activity…'));
    }
    list.forEach(function (a) {
      var row = document.createElement('div');
      row.className = 'htop-bar';
      row.title = String(a.name) + ': ' + totalTokens(a.tokens).toLocaleString() + ' tokens (relative to busiest agent)';
      var nm = document.createElement('span');
      nm.className = 'htop-bar-name';
      nm.textContent = String(a.name) + ' · ' + formatCompactNumber(totalTokens(a.tokens)) + ' tokens';
      row.appendChild(nm);
      row.appendChild(createTokenMeter(totalTokens(a.tokens), max));
      dom.htopBars.appendChild(row);
    });
    var running = Array.from(state.agents.values()).filter(function (a) { return normalizeStatus(a.status) === 'working'; }).length;
    dom.htopAgents.textContent = running + ' working · ' + list.length + ' active';
  }

  function tickClock() {
    dom.htopUptime.textContent = fmtElapsed(Date.now() - state.startedAt);
  }

  // Keep transition history independent of filtering and DOM lifetime.
  var previousStatuses = new Map();
  var decisions = new Map();
  var reasons = new Map();
  var drafts = new Map();
  var announcements = procCell('sr-only', '');
  announcements.setAttribute('aria-live', 'polite');
  announcements.setAttribute('aria-atomic', 'true');
  dom.agentList.before(announcements);
  var activeDetail = document.createElement('div');
  dom.activeAgentName.closest('.agent-title-row').after(activeDetail);

  function ringOnce(dot) {
    if (!dot.animate || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    dot.animate([{ boxShadow: '0 0 0 0 var(--st-working-dot)' },
      { boxShadow: '0 0 0 7px transparent' }], { duration: 200, iterations: 1 });
  }

  function agentInk(name) {
    var hash = 0x811c9dc5;
    new TextEncoder().encode(name).forEach(function (byte) {
      hash = Math.imul(hash ^ byte, 0x01000193);
    });
    return 'var(--agent-' + ((hash >>> 0) % 8 + 1) + ')';
  }

  function updateReason(name, messages) {
    var error = messages.slice().reverse().find(function (msg) { return msg.role === 'error'; });
    if (error) reasons.set(name, extractMessageText(error));
  }

  async function loadReason(agent) {
    var name = agent.name;
    try {
      var feed = await apiFetch('/api/agents/' + encodeURIComponent(name) + '/feed?limit=10');
      if (state.agents.get(name)?.status !== 'error' || reasons.has(name)) return;
      updateReason(name, Array.isArray(feed) ? feed : feed.messages || []);
      renderSidebar();
      if (state.selected === name) renderActiveHeader();
    } catch (_) { /* The full feed has its own retry control. */ }
  }

  function renderDetail(box, agent) {
    var name = agent.name;
    var waiting = agent.status === 'waiting';
    var id = agent.waiting_id;
    var decision = decisions.get(id);
    var reason = agent.error_reason || agent.error || agent.last_error || agent.reason || reasons.get(name);
    var signature = JSON.stringify([name, agent.status, id, agent.mode, agent.next_mode,
      agent.allow_disabled_reason, agent.operation, agent.task, reason, decision, state.disconnected]);
    if (box.signature === signature) return;
    box.signature = signature;
    box.replaceChildren();
    box.hidden = !waiting && agent.status !== 'error';
    if (box.hidden) return;
    if (!waiting) {
      var details = document.createElement('details');
      var summary = document.createElement('summary');
      summary.textContent = String(reason || 'Agent failed. Check the conversation for details.').split(/\r?\n/)[0];
      details.append(summary, procCell('error-full', reason || 'No additional details available.'));
      box.className = 'agent-error';
      box.appendChild(details);
      return;
    }
    box.className = 'permission';
    var step = agent.next_mode ? (agent.mode || 'Current mode') + ' \u2192 ' + agent.next_mode : '';
    var unavailable = agent.allow_disabled_reason || (!step && 'No safe permission step is available.');
    box.appendChild(procCell('operation', agent.operation || agent.task || 'Permission requested'));
    box.appendChild(procCell('permission-mode', unavailable || step));
    var actions = document.createElement('div');
    actions.className = 'permission-actions';
    ['allow', 'deny'].forEach(function (choice) {
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-sm ' + (choice === 'allow' ? 'btn-primary' : 'btn-secondary');
      button.textContent = choice === 'allow' ? 'Allow' : 'Deny';
      button.dataset.decision = choice;
      button.disabled = !id || state.disconnected || Boolean(decision && decision.pending) ||
        (choice === 'allow' && Boolean(unavailable));
      button.addEventListener('click', function () { decide(name, id, choice); });
      actions.appendChild(button);
    });
    box.appendChild(actions);
    if (decision && decision.error) {
      var failure = procCell('field-error', decision.error);
      failure.setAttribute('role', 'status');
      box.appendChild(failure);
    }
  }

  function refreshDecisions() {
    renderSidebar();
    renderActiveHeader();
  }

  async function decide(name, id, choice) {
    var agent = state.agents.get(name);
    var current = decisions.get(id);
    if (!id || !agent || agent.status !== 'waiting' || agent.waiting_id !== id ||
        state.disconnected || state.unauthorized || (current && current.pending) ||
        (choice === 'allow' && (!agent.next_mode || agent.allow_disabled_reason))) return;
    var request = { pending: true };
    decisions.set(id, request);
    refreshDecisions();
    try {
      var result = await apiFetch('/api/agents/' + encodeURIComponent(name) + '/permission', {
        method: 'POST', body: { decision: choice, waiting_id: id }
      });
      if (!result || !result.agent || result.agent.name !== name) throw new Error('Could not confirm the decision.');
      var latest = state.agents.get(name);
      if (latest && latest.status === 'waiting' && latest.waiting_id === id) {
        handleWsEvent({ type: 'agent', agent: result.agent });
      }
      decisions.delete(id);
    } catch (err) {
      if (err instanceof AuthError) return;
      request.error = err.message;
      showToast('Decision failed. ' + err.message, 'error');
      refreshDecisions();
      try {
        await loadAgents();
        request.pending = false;
        if (!state.agents.has(name) || state.agents.get(name).waiting_id !== id) decisions.delete(id);
      } catch (error) {
        request.refreshFailed = true;
        request.error += ' Refresh failed. Try again above.';
        showDashboardError(error);
      }
    }
    refreshDecisions();
  }

  function createSidebarAgentNode(name) {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'agent-item';
    btn.setAttribute('data-agent-name', name);

    var dot = document.createElement('span');
    dot.className = 'status-dot';
    dot.setAttribute('aria-hidden', 'true');
    btn.appendChild(dot);

    var nameEl = document.createElement('span');
    nameEl.className = 'agent-item-name';
    nameEl.title = name;
    var nameText = document.createTextNode(name);
    nameEl.appendChild(nameText);
    var unreadEl = document.createElement('span');
    unreadEl.className = 'unread-badge';
    unreadEl.hidden = true;
    nameEl.appendChild(unreadEl);
    btn.appendChild(nameEl);

    var providerEl = procCell('proc-provider', '');
    btn.appendChild(providerEl);

    var stateEl = procCell('proc-state', '');
    btn.appendChild(stateEl);

    var taskEl = procCell('proc-task', '');
    btn.appendChild(taskEl);

    var usageEl = procCell('proc-usage', '');
    btn.appendChild(usageEl);

    var meter = createTokenMeter(0, 0);
    var meterFill = meter.querySelector('.token-meter-fill');
    btn.appendChild(meter);

    var row = document.createElement('div');
    row.className = 'agent-row';
    var detail = document.createElement('div');
    row.append(btn, detail);
    return { row: row, detail: detail, btn: btn, dot: dot, unreadEl: unreadEl, providerEl: providerEl, stateEl: stateEl, taskEl: taskEl, usageEl: usageEl, meter: meter, meterFill: meterFill, sig: '' };
  }

  // Apply socket state immediately, but share one paint across a burst of events.
  var sidebarFrame = 0;
  var headerDirty = false;
  function scheduleSidebar(updateHeader) {
    headerDirty = headerDirty || updateHeader;
    if (sidebarFrame) return;
    sidebarFrame = window.requestAnimationFrame(function () {
      sidebarFrame = 0;
      renderSidebar();
      if (headerDirty) renderActiveHeader();
      headerDirty = false;
    });
  }

  function renderSidebar() {
    if (sceneActive) syncScene();
    if (state.view === 'usage') renderBars();
    var agents = Array.from(state.agents.values());
    var changes = [];
    var started = new Set();
    agents.forEach(function (agent) {
      var name = agent.name;
      var before = previousStatuses.get(name);
      var status = normalizeStatus(agent.status);
      if (before === status) return;
      previousStatuses.set(name, status);
      if (before) changes.push(name + ' ' + statusLabel(status));
      if (status === 'working' && !state.disconnected) started.add(name);
      if (status !== 'error') reasons.delete(name);
      else if (!agent.error && !agent.error_reason && !agent.last_error && !agent.reason) {
        updateReason(name, state.feeds.get(name) || []);
        if (!reasons.has(name)) loadReason(agent);
      }
    });
    if (changes.length) announcements.textContent = changes.join(', ');
    var working = agents.filter(function (a) { return normalizeStatus(a.status) === 'working'; });
    document.getElementById('header-working').textContent = state.agentsLoaded ? String(working.length) : '\u2014';
    var allAgents = agents.filter(function (a) {
      return state.showStopped || state.statusFilter === 'stopped' || normalizeStatus(a.status) !== 'stopped';
    });
    var maxTokens = allAgents.reduce(function (max, agent) {
      return Math.max(max, totalTokens(agent.tokens));
    }, 0);

    var q = state.filter.trim().toLowerCase();
    var visible = allAgents.filter(function (a) {
      return (state.statusFilter === 'all' || normalizeStatus(a.status) === state.statusFilter) &&
        [a.name, a.backend, a.model, a.task, a.cwd, a.status, statusLabel(a.status)].join(' ').toLowerCase().indexOf(q) !== -1;
    });
    visible.sort(function (a, b) {
      return Number(b.status === 'waiting') - Number(a.status === 'waiting');
    });
    dom.agentList.setAttribute('aria-busy', state.agentsLoaded || state.agentsError ? 'false' : 'true');
    dom.agentCount.textContent = visible.length === allAgents.length ? String(allAgents.length) : visible.length + '/' + allAgents.length;
    dom.agentCount.setAttribute('aria-label', visible.length + ' of ' + allAgents.length + ' agents shown');
    dom.clearFilters.hidden = !q && state.statusFilter === 'all' && !state.showStopped;

    var visibleNames = new Set();
    visible.forEach(function (a) { visibleNames.add(String(a.name)); });

    // Remove nodes no longer visible
    state.sidebarNodes.forEach(function (entry, key) {
      if (!visibleNames.has(key)) {
        entry.row.remove();
        state.sidebarNodes.delete(key);
      }
    });

    if (visible.length === 0) {
      dom.sidebarEmpty.hidden = false;
      dom.sidebarEmpty.classList.toggle('is-loading', !state.agentsLoaded && !state.agentsError);
      var emptyMsg = dom.sidebarEmpty.querySelector('p');
      if (emptyMsg) {
        emptyMsg.textContent = !state.agentsLoaded ? (state.agentsError ? 'Agents could not be loaded. Use Try again above.' : 'Loading your agents…') : (q || state.statusFilter !== 'all') ? 'No agents match. Try another search or clear the filters.' : 'No active agents yet. Create one to get started, or show stopped agents.';
      }
      dom.emptyNewAgentBtn.hidden = !state.agentsLoaded || Boolean(q) || state.statusFilter !== 'all';
      return;
    }

    dom.sidebarEmpty.hidden = true;
    var focused = dom.agentList.contains(document.activeElement) ? document.activeElement : null;
    var expectedAfter = dom.sidebarEmpty;

    visible.forEach(function (agent) {
      var name = String(agent.name);
      var status = normalizeStatus(agent.status);
      var isSelected = state.selected === name;
      var unread = state.unread.get(name) || 0;
      var tok = totalTokens(agent.tokens);
      var costStr = formatCost(agent.cost);
      var pct = maxTokens > 0 ? Math.min(100, tok / maxTokens * 100) : 0;
      var sig = [status, isSelected ? 1 : 0, unread, tok, costStr, Math.round(pct), agent.backend || '', agent.model || '', agent.task || ''].join('\0');

      var entry = state.sidebarNodes.get(name);
      if (!entry) {
        entry = createSidebarAgentNode(name);
        state.sidebarNodes.set(name, entry);
      }
      if (entry.sig !== sig) {
        entry.sig = sig;
        entry.row.dataset.status = status;
        entry.btn.classList.toggle('is-selected', isSelected);
        entry.btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
        entry.btn.setAttribute('aria-label', name + ', ' + statusLabel(status) + ', provider ' + (agent.backend || 'unknown') + ', ' + formatCompactNumber(tok) + ' tokens' + (unread ? ', ' + unread + ' unread messages' : ''));
        entry.dot.setAttribute('data-status', status);
        if (unread > 0 && !isSelected) {
          entry.unreadEl.hidden = false;
          entry.unreadEl.textContent = unread > 99 ? '99+' : String(unread);
          entry.unreadEl.setAttribute('aria-label', unread + ' unread messages');
        } else {
          entry.unreadEl.hidden = true;
        }
        entry.providerEl.textContent = (agent.backend || 'Agent') + ' · ' + (agent.model || 'Default model');
        entry.stateEl.textContent = statusLabel(status);
        entry.stateEl.setAttribute('data-status', status);
        var taskStr = String(agent.task || 'No task yet. Send a message to begin.').replace(/\s+/g, ' ').trim();
        entry.taskEl.textContent = taskStr;
        entry.taskEl.title = taskStr;
        entry.usageEl.textContent = formatCompactNumber(tok) + ' tokens · ' + (costStr === '-' ? '-' : costStr + ' estimated');
        entry.meterFill.style.width = pct + '%';
      }
      renderDetail(entry.detail, agent);
      if (entry.row.previousElementSibling !== expectedAfter) {
        expectedAfter.insertAdjacentElement('afterend', entry.row);
      }
      expectedAfter = entry.row;
      if (started.has(name)) {
        var inFeed = isSelected && mobileLayout.matches && shell.dataset.tab === 'feed';
        ringOnce(inFeed ? dom.activeStatusDot : entry.dot);
      }
    });
    if (focused && focused.isConnected && focused !== document.activeElement) focused.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------------
  // Rendering: Selected Agent Header & Chat Feed
  // ------------------------------------------------------------------------
  function renderActiveHeader() {
    var isManager = state.selected === MANAGER_KEY;
    var agent = isManager ? state.manager : (state.selected ? state.agents.get(state.selected) : null);
    if (!agent) {
      dom.emptyStage.hidden = false;
      dom.emptyStage.querySelector('h1').textContent = state.agents.size ? 'Select an agent' : 'Create your first agent';
      dom.agentStage.hidden = true;
      updateActionBar();
      return;
    }

    dom.emptyStage.hidden = true;
    dom.agentStage.hidden = false;

    var status = normalizeStatus(agent.status);
    if (isManager) {
      activeDetail.hidden = true;
      activeDetail.signature = null;
    } else renderDetail(activeDetail, agent);
    dom.activeStatusDot.setAttribute('data-status', status);
    dom.activeAgentName.textContent = isManager ? 'Manager' : agent.name;
    dom.activeStatusBadge.setAttribute('data-status', status);
    dom.activeStatusBadge.textContent = statusLabel(status);
    dom.activeBackendBadge.textContent = isManager ? 'orchestrator' : (agent.backend || 'unknown');

    // Build metadata strip only when values change
    var metaItems = [
      { key: 'Model', val: agent.model || 'default' },
      { key: 'Mode', val: agent.mode || 'default' },
      { key: 'Folder', val: agent.cwd || '.', mono: true },
      { key: 'Tokens', val: formatCompactNumber(totalTokens(agent.tokens)) },
      { key: 'Estimated cost', val: formatCost(agent.cost) }
    ];
    var metaKey = metaItems.map(function (it) { return it.val; }).join('\0');
    if (state.headerMetaKey !== metaKey) {
      state.headerMetaKey = metaKey;
      dom.activeAgentMeta.textContent = '';
      metaItems.forEach(function (item) {
        var wrap = document.createElement('span');
        wrap.className = 'meta-item';
        var k = document.createElement('span');
        k.className = 'meta-key';
        k.textContent = item.key + ':';
        var v = document.createElement('span');
        v.className = 'meta-val' + (item.mono ? ' mono' : '');
        v.textContent = item.val;
        if (item.mono) v.title = item.val;
        wrap.appendChild(k);
        wrap.appendChild(v);
        dom.activeAgentMeta.appendChild(wrap);
      });
    }

    if (!isManager && agent.task && String(agent.task).trim()) {
      dom.activeAgentTask.hidden = false;
      dom.activeAgentTask.textContent = String(agent.task).trim();
    } else {
      dom.activeAgentTask.hidden = true;
      dom.activeAgentTask.textContent = '';
    }

    dom.stopAgentBtn.hidden = isManager;
    dom.removeAgentBtn.hidden = isManager;
    dom.removeAgentBtn.disabled = Boolean(state.disconnected);
    dom.stopAgentBtn.disabled = state.disconnected || status === 'stopped' || state.stopping.has(state.selected);
    dom.composerSendBtn.disabled = state.disconnected || (!isManager && status === 'stopped') || state.sending.has(state.selected) || hasUploadingAttachments('composer');
    dom.composerInput.disabled = state.disconnected || (!isManager && status === 'stopped');
    dom.composerAttachBtn.disabled = state.disconnected || (!isManager && status === 'stopped');
    dom.composerInput.placeholder = status === 'stopped' && !isManager ? 'This agent has stopped. Create a new agent to continue.' : 'Write a message…';
    updateActionBar();
  }

  // ------------------------------------------------------------------------
  // Attachments (Composer + New Agent Modal)
  // ------------------------------------------------------------------------
  var MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
  var attachSeq = 0;

  function createSvgIcon(kind) {
    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('width', '15');
    svg.setAttribute('height', '15');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '2');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    if (kind === 'image') {
      var rect = document.createElementNS(svg.namespaceURI, 'rect');
      rect.setAttribute('x', '3'); rect.setAttribute('y', '3'); rect.setAttribute('width', '18'); rect.setAttribute('height', '18'); rect.setAttribute('rx', '2');
      var circle = document.createElementNS(svg.namespaceURI, 'circle');
      circle.setAttribute('cx', '8.5'); circle.setAttribute('cy', '8.5'); circle.setAttribute('r', '1.5');
      var poly = document.createElementNS(svg.namespaceURI, 'polyline');
      poly.setAttribute('points', '21 15 16 10 5 21');
      svg.appendChild(rect); svg.appendChild(circle); svg.appendChild(poly);
    } else if (kind === 'folder') {
      var path = document.createElementNS(svg.namespaceURI, 'path');
      path.setAttribute('d', 'M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z');
      svg.appendChild(path);
    } else {
      var p1 = document.createElementNS(svg.namespaceURI, 'path');
      p1.setAttribute('d', 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z');
      var p2 = document.createElementNS(svg.namespaceURI, 'polyline');
      p2.setAttribute('points', '14 2 14 8 20 8');
      svg.appendChild(p1); svg.appendChild(p2);
    }
    return svg;
  }

  function hasUploadingAttachments(scope) {
    return (state.attachments[scope] || []).some(function (item) { return item.status === 'uploading'; });
  }

  function getReadyAttachmentIds(scope) {
    return (state.attachments[scope] || [])
      .filter(function (item) { return item.status === 'ready' && item.id != null && item.id !== ''; })
      .map(function (item) { return item.id; });
  }

  function syncAttachmentSubmitState(scope) {
    if (scope === 'composer') renderActiveHeader();
    else if (scope === 'modal') dom.createAgentSubmit.disabled = state.creating || !state.metaLoaded || hasUploadingAttachments('modal');
  }

  function renderAttachments(scope) {
    var container = scope === 'composer' ? dom.composerAttachments : dom.modalAttachments;
    var list = state.attachments[scope] || [];
    container.textContent = '';
    container.hidden = list.length === 0;
    if (!list.length) return;

    var frag = document.createDocumentFragment();
    list.forEach(function (item) {
      var chip = document.createElement('div');
      chip.className = 'attach-chip';
      chip.setAttribute('data-status', item.status);

      if (item.thumbUrl) {
        var img = document.createElement('img');
        img.className = 'attach-thumb';
        img.src = item.thumbUrl;
        img.alt = '';
        chip.appendChild(img);
      } else {
        var icon = document.createElement('span');
        icon.className = 'attach-icon';
        icon.appendChild(createSvgIcon(/^image\//i.test(item.mime || '') ? 'image' : 'file'));
        chip.appendChild(icon);
      }

      var info = document.createElement('div');
      info.className = 'attach-info';
      var nameEl = document.createElement('span');
      nameEl.className = 'attach-name';
      nameEl.textContent = item.name;
      nameEl.title = item.name;
      info.appendChild(nameEl);

      var metaEl = document.createElement('span');
      metaEl.className = 'attach-meta';
      if (item.status === 'error') {
        metaEl.textContent = item.error || 'Upload failed';
        metaEl.title = item.error || 'Upload failed';
      } else if (item.status === 'uploading') {
        metaEl.textContent = 'Uploading ' + Math.round(item.progress) + '% · ' + formatBytes(item.size);
      } else {
        metaEl.textContent = formatBytes(item.size);
      }
      info.appendChild(metaEl);

      if (item.status === 'uploading') {
        var bar = document.createElement('span');
        bar.className = 'attach-progress';
        bar.setAttribute('role', 'progressbar');
        bar.setAttribute('aria-valuemin', '0');
        bar.setAttribute('aria-valuemax', '100');
        bar.setAttribute('aria-valuenow', String(Math.round(item.progress)));
        var fill = document.createElement('span');
        fill.className = 'attach-progress-fill';
        fill.style.width = Math.max(4, Math.min(100, item.progress)) + '%';
        bar.appendChild(fill);
        info.appendChild(bar);
      }

      chip.appendChild(info);

      var rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'attach-remove';
      rm.textContent = '×';
      rm.setAttribute('aria-label', 'Remove ' + item.name);
      rm.title = 'Remove ' + item.name;
      rm.addEventListener('click', function () { removeAttachment(scope, item.localId, false); });
      chip.appendChild(rm);

      frag.appendChild(chip);
    });
    container.appendChild(frag);
  }

  function removeAttachment(scope, localId, skipDelete) {
    var list = state.attachments[scope] || [];
    var idx = list.findIndex(function (it) { return it.localId === localId; });
    if (idx === -1) return;
    var item = list.splice(idx, 1)[0];
    if (item.xhr) {
      try { item.xhr.abort(); } catch (_) {}
      item.xhr = null;
    }
    if (item.thumbUrl) {
      try { URL.revokeObjectURL(item.thumbUrl); } catch (_) {}
      item.thumbUrl = null;
    }
    if (!state.disconnected && !skipDelete && item.id) {
      fetch('/api/uploads/' + encodeURIComponent(item.id), { method: 'DELETE', credentials: 'same-origin' }).catch(function () {});
    }
    renderAttachments(scope);
    syncAttachmentSubmitState(scope);
  }

  function clearAttachments(scope, deleteRemote) {
    var list = (state.attachments[scope] || []).slice();
    state.attachments[scope] = [];
    list.forEach(function (item) {
      if (item.xhr) {
        try { item.xhr.abort(); } catch (_) {}
        item.xhr = null;
      }
      if (item.thumbUrl) {
        try { URL.revokeObjectURL(item.thumbUrl); } catch (_) {}
        item.thumbUrl = null;
      }
      if (!state.disconnected && deleteRemote && item.id) {
        fetch('/api/uploads/' + encodeURIComponent(item.id), { method: 'DELETE', credentials: 'same-origin' }).catch(function () {});
      }
    });
    renderAttachments(scope);
    syncAttachmentSubmitState(scope);
  }

  function uploadAttachment(scope, file) {
    if (!file || state.disconnected) return;
    var name = file.name || ('pasted-image.' + ((file.type && file.type.split('/')[1]) || 'png'));
    var mime = file.type || 'application/octet-stream';
    var size = Number(file.size) || 0;
    var thumbUrl = null;
    if (/^image\//i.test(mime) && typeof URL !== 'undefined' && URL.createObjectURL) {
      try { thumbUrl = URL.createObjectURL(file); } catch (_) {}
    }

    var item = {
      localId: ++attachSeq,
      id: null,
      name: name,
      size: size,
      mime: mime,
      status: 'uploading',
      progress: 0,
      error: '',
      thumbUrl: thumbUrl,
      xhr: null
    };
    state.attachments[scope].push(item);

    if (size > MAX_UPLOAD_BYTES) {
      item.status = 'error';
      item.error = 'File exceeds 25 MB limit (' + formatBytes(size) + ')';
      renderAttachments(scope);
      syncAttachmentSubmitState(scope);
      return;
    }

    renderAttachments(scope);
    syncAttachmentSubmitState(scope);

    var form = new FormData();
    form.append('file', file, name);

    var xhr = new XMLHttpRequest();
    item.xhr = xhr;
    xhr.open('POST', '/api/uploads', true);
    xhr.withCredentials = true;

    if (xhr.upload) {
      xhr.upload.onprogress = function (ev) {
        if (!ev.lengthComputable) return;
        item.progress = Math.min(99, Math.round((ev.loaded / ev.total) * 100));
        renderAttachments(scope);
      };
    }

    xhr.onload = function () {
      item.xhr = null;
      if (xhr.status === 401) {
        showUnauthorized();
        item.status = 'error';
        item.error = 'Authentication required';
        renderAttachments(scope);
        syncAttachmentSubmitState(scope);
        return;
      }
      var data = null;
      try { data = JSON.parse(xhr.responseText || 'null'); } catch (_) {}
      if (xhr.status >= 200 && xhr.status < 300 && data && data.id != null) {
        item.id = String(data.id);
        if (data.name) item.name = String(data.name);
        if (data.size != null && isFinite(Number(data.size))) item.size = Number(data.size);
        if (data.mime) item.mime = String(data.mime);
        item.status = 'ready';
        item.progress = 100;
      } else {
        var detail = (data && (data.detail || data.error || data.message)) || ('Upload failed (' + xhr.status + ')');
        item.status = 'error';
        item.error = String(detail);
      }
      renderAttachments(scope);
      syncAttachmentSubmitState(scope);
    };

    xhr.onerror = function () {
      item.xhr = null;
      item.status = 'error';
      item.error = 'Upload failed. Check server connection.';
      renderAttachments(scope);
      syncAttachmentSubmitState(scope);
    };

    xhr.onabort = function () {
      item.xhr = null;
    };

    try {
      xhr.send(form);
    } catch (err) {
      item.xhr = null;
      item.status = 'error';
      item.error = err.message || 'Upload failed';
      renderAttachments(scope);
      syncAttachmentSubmitState(scope);
    }
  }

  function handleFilesAdded(scope, fileList) {
    if (!fileList || !fileList.length) return;
    Array.from(fileList).forEach(function (file) { uploadAttachment(scope, file); });
  }

  function bindDropzone(zoneEl, scope, isDisabledFn) {
    var dragDepth = 0;
    zoneEl.addEventListener('dragenter', function (e) {
      if (isDisabledFn() || !e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
      e.preventDefault();
      dragDepth += 1;
      zoneEl.classList.add('is-dragover');
    });
    zoneEl.addEventListener('dragover', function (e) {
      if (isDisabledFn() || !e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';
    });
    zoneEl.addEventListener('dragleave', function () {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) zoneEl.classList.remove('is-dragover');
    });
    zoneEl.addEventListener('drop', function (e) {
      dragDepth = 0;
      zoneEl.classList.remove('is-dragover');
      if (isDisabledFn() || !e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
      e.preventDefault();
      handleFilesAdded(scope, e.dataTransfer.files);
    });
  }

  function bindImagePaste(inputEl, scope, isDisabledFn) {
    inputEl.addEventListener('paste', function (e) {
      if (isDisabledFn() || !e.clipboardData) return;
      var files = [];
      if (e.clipboardData.items && e.clipboardData.items.length) {
        Array.from(e.clipboardData.items).forEach(function (it) {
          if (it.kind === 'file' && /^image\//i.test(it.type || '')) {
            var f = it.getAsFile();
            if (f) files.push(f);
          }
        });
      } else if (e.clipboardData.files && e.clipboardData.files.length) {
        Array.from(e.clipboardData.files).forEach(function (f) {
          if (/^image\//i.test(f.type || '')) files.push(f);
        });
      }
      if (!files.length) return;
      var plain = e.clipboardData.getData('text/plain');
      if (!plain) e.preventDefault();
      handleFilesAdded(scope, files);
    });
  }

  var ROLE_LABELS = {
    user: 'You',
    agent: 'Agent',
    tool: 'Tool',
    result: 'Result',
    error: 'Error'
  };


  // ------------------------------------------------------------------------
  // Manager replies: the ```crewtop action block is never shown raw (mirrors manager.split_blocks).
  // ------------------------------------------------------------------------
  var ACTION_OPEN = '```crewtop';

  function splitActionBlocks(text) {
    var out = [], pos = 0, i;
    text = text.replace(/\r\n?/g, '\n');
    while ((i = text.indexOf(ACTION_OPEN, pos)) >= 0) {
      var end = i + ACTION_OPEN.length;
      if (end < text.length && !/\s/.test(text[end])) { out.push({ text: text.slice(pos, end) }); pos = end; continue; }
      out.push({ text: text.slice(pos, i) });
      var body = /[ \t]*\n([\s\S]*?)^[ \t]*```[ \t]*$/my;
      body.lastIndex = end;
      var m = body.exec(text);
      if (m) { out.push({ raw: m[1], closed: true }); pos = body.lastIndex; }
      else { out.push({ raw: text.slice(end).trim(), closed: false }); return out; }
    }
    // hold back a fence still arriving in chunks (only at a line start, so inline backticks survive)
    var tail = text.slice(pos).replace(/(^|\n)[ \t]*`{1,3}(?:a(?:j(?:a(?:n(?:t(?:o(?:p)?)?)?)?)?)?)?$/, '$1');
    out.push({ text: tail });
    return out;
  }

  function summarizeActions(acts) {
    var verbs = [['spawn', 'Started', 'name'], ['send', 'messaged', 'to'], ['stop', 'stopped', 'name']];
    var parts = [];
    verbs.forEach(function (v) {
      var names = acts.filter(function (a) { return a.do === v[0]; }).map(function (a) { return String(a[v[2]] || a.name || '?'); });
      if (names.length) parts.push(v[1] + ' ' + names.join(', '));
    });
    var other = acts.filter(function (a) { return !verbs.some(function (v) { return v[0] === a.do; }); }).map(function (a) { return String(a.do); });
    if (other.length) parts.push('unknown action ' + other.join(', '));
    var line = parts.join(', ');
    return line.charAt(0).toUpperCase() + line.slice(1);
  }

  function actionSummary(part) {
    if (!part.closed) return 'Assigning tasks…';
    var data;
    try { data = JSON.parse(part.raw); } catch (_) { return 'Could not read the task list'; }
    var list = Array.isArray(data) ? data : [data];
    var acts = list.filter(function (a) { return a && typeof a === 'object' && a.do; });
    var line = summarizeActions(acts) || 'Assigned tasks';
    return acts.length < list.length ? line + ' (' + (list.length - acts.length) + ' invalid skipped)' : line;
  }

  function renderManagerBody(body, text) {
    splitActionBlocks(text).forEach(function (part) {
      if (part.raw == null) {
        if (!part.text.trim()) return;
        var div = document.createElement('div');
        div.innerHTML = renderMarkdownCached(part.text);
        body.appendChild(div);
        return;
      }
      var details = document.createElement('details');
      details.className = 'tool-details action-block';
      var summary = document.createElement('summary');
      summary.innerHTML = '<span class="tool-summary-left"><svg class="tool-chevron" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true"><polyline points="9 18 15 12 9 6"></polyline></svg><span class="tool-summary-preview"></span></span>';
      summary.querySelector('.tool-summary-preview').textContent = actionSummary(part);
      var content = document.createElement('div');
      content.className = 'tool-details-content';
      var pre = document.createElement('pre');
      pre.className = 'tool-pre';
      pre.textContent = part.raw.trim();
      content.appendChild(pre);
      details.appendChild(summary);
      details.appendChild(content);
      body.appendChild(details);
    });
  }

  function populateMessageBody(body, role, text, agentName, streaming) {
    body.classList.toggle('stream-tail', Boolean(streaming && role === 'agent'));
    if (streaming && role === 'agent') {
      var tail = body.firstChild;
      if (tail && tail.nodeType === Node.TEXT_NODE && !tail.nextSibling && text.startsWith(tail.data)) {
        tail.appendData(text.slice(tail.length));
      } else {
        body.textContent = text;
      }
      return;
    }
    var isLongToolOutput = role === 'tool' || role === 'result';
    if (isLongToolOutput) {
      body.classList.remove('md');
      var lines = text.split('\n');
      var wasOpen = Boolean(body.querySelector('details[open]'));
      body.textContent = '';

      var details = document.createElement('details');
      details.className = 'tool-details';
      if (wasOpen) details.open = true;

      var summary = document.createElement('summary');
      var left = document.createElement('span');
      left.className = 'tool-summary-left';

      var chevron = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      chevron.setAttribute('class', 'tool-chevron');
      chevron.setAttribute('width', '14');
      chevron.setAttribute('height', '14');
      chevron.setAttribute('viewBox', '0 0 24 24');
      chevron.setAttribute('fill', 'none');
      chevron.setAttribute('stroke', 'currentColor');
      chevron.setAttribute('stroke-width', '2.4');
      chevron.setAttribute('aria-hidden', 'true');
      var poly = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
      poly.setAttribute('points', '9 18 15 12 9 6');
      chevron.appendChild(poly);
      left.appendChild(chevron);

      var firstLine = (lines.find(function (l) { return l.trim().length > 0; }) || 'Output').trim();
      var preview = document.createElement('span');
      preview.className = 'tool-summary-preview';
      preview.textContent = firstLine.length > 90 ? firstLine.slice(0, 90) + '…' : firstLine;
      left.appendChild(preview);

      var meta = document.createElement('span');
      meta.className = 'tool-summary-meta';
      meta.textContent = lines.length + ' lines · ' + text.length + ' chars';

      summary.appendChild(left);
      summary.appendChild(meta);
      details.appendChild(summary);

      var content = document.createElement('div');
      content.className = 'tool-details-content';
      var pre = document.createElement('pre');
      pre.className = 'tool-pre';
      pre.textContent = text;
      content.appendChild(pre);
      details.appendChild(content);

      body.appendChild(details);
    } else {
      body.classList.add('md');
      if (role === 'agent' && (agentName || state.selected) === MANAGER_KEY) {
        body.textContent = '';
        renderManagerBody(body, text);
      } else {
        body.innerHTML = renderMarkdownCached(text);
      }
    }
  }

  function createMessageElement(msg, agentName, streaming) {
    var role = normalizeRole(msg.role);
    var text = extractMessageText(msg);

    var article = document.createElement('article');
    article.className = 'msg-card';
    article.setAttribute('data-role', role);
    if (msg.id != null) {
      article.setAttribute('data-msg-id', String(msg.id));
    }

    var header = document.createElement('div');
    header.className = 'msg-header';

    var roleWrap = document.createElement('div');
    roleWrap.className = 'msg-role-wrap';

    var roleTag = document.createElement('span');
    roleTag.className = 'msg-role-tag';
    roleTag.textContent = ROLE_LABELS[role] || role;
    if (role === 'agent') {
      var author = agentName === MANAGER_KEY ? 'Manager' : agentName;
      article.style.setProperty('--agent-ink', agentInk(author));
      roleTag.textContent = author;
    }
    roleWrap.appendChild(roleTag);

    header.appendChild(roleWrap);

    var timeText = formatTimestamp(msg.ts);
    if (timeText) {
      var timeEl = document.createElement('time');
      timeEl.className = 'msg-time';
      timeEl.textContent = timeText;
      header.appendChild(timeEl);
    }

    var body = document.createElement('div');
    body.className = 'msg-body';
    populateMessageBody(body, role, text, agentName, streaming);

    article.appendChild(header);
    article.appendChild(body);
    if (Array.isArray(msg.attachments) && msg.attachments.length) {
      var attWrap = document.createElement('div');
      attWrap.className = 'msg-attachments';
      attWrap.setAttribute('aria-label', 'Attachments');
      msg.attachments.forEach(function (att) {
        if (!att || typeof att !== 'object') return;
        var chip = document.createElement('span');
        chip.className = 'msg-attach-chip';
        var mime = att.mime ? String(att.mime) : '';
        chip.appendChild(createSvgIcon(/^image\//i.test(mime) ? 'image' : 'file'));
        var nm = document.createElement('span');
        nm.className = 'msg-attach-name';
        var label = att.name ? String(att.name) : (att.id ? String(att.id) : 'Attachment');
        nm.textContent = label;
        nm.title = label + (mime ? ' (' + mime + ')' : '');
        chip.appendChild(nm);
        attWrap.appendChild(chip);
      });
      if (attWrap.children.length) article.appendChild(attWrap);
    }
    return article;
  }

  function updateMessageElement(card, msg, agentName, streaming) {
    var role = normalizeRole(msg.role);
    var text = extractMessageText(msg);
    if (card.getAttribute('data-role') !== role) {
      card.setAttribute('data-role', role);
      var roleTag = card.querySelector('.msg-role-tag');
      if (roleTag) {
        var author = agentName === MANAGER_KEY ? 'Manager' : agentName;
        roleTag.textContent = role === 'agent' ? author : ROLE_LABELS[role] || role;
        if (role === 'agent') card.style.setProperty('--agent-ink', agentInk(author));
      }
    }
    var body = card.querySelector('.msg-body');
    if (body) populateMessageBody(body, role, text, agentName, streaming);
  }

  var FEED_PAGE_SIZE = 100;
  var FEED_WINDOW = 300;
  var STREAM_THROTTLE_MS = 100;

  // History and streaming patches are silent. Only completed arrivals enter this region.
  dom.chatFeed.setAttribute('aria-live', 'off');
  var feedLive = procCell('sr-only', '');
  feedLive.setAttribute('aria-live', 'polite');
  feedLive.setAttribute('aria-relevant', 'additions');
  dom.chatFeed.after(feedLive);

  function getFeedMeta(agentName) {
    var meta = state.feedMeta.get(agentName);
    if (!meta) {
      meta = { start: 0, end: 0, hasMore: false, loadingOlder: false, serverMore: false,
        unseen: new Set(), tail: null, tailTimer: null };
      state.feedMeta.set(agentName, meta);
    }
    return meta;
  }

  function messageKey(msg) {
    return msg.id == null ? msg : String(msg.id);
  }

  function isNearBottom(el) {
    return el.scrollHeight - el.scrollTop - el.clientHeight <= 80;
  }

  function readerMovedUp() {
    return dom.chatFeed.clientHeight && dom.chatFeed.scrollTop < state.pinnedTop && !isNearBottom(dom.chatFeed);
  }

  function updateJump(meta) {
    var count = meta.unseen.size;
    var label = count ? count + ' new' : 'Jump to latest';
    var hidden = state.followLatest && !count;
    if (dom.jumpLatestBtn.hidden === hidden && dom.jumpLatestBtn.getAttribute('aria-label') === label) return;
    dom.jumpLatestBtn.querySelector('span').textContent = label;
    dom.jumpLatestBtn.setAttribute('aria-label', label);
    dom.jumpLatestBtn.hidden = hidden;
    updateActionBar();
  }

  function scrollFeedToBottom() {
    if (!state.selected) return;
    var meta = getFeedMeta(state.selected);
    var list = state.feeds.get(state.selected) || [];
    if (meta.end < list.length) {
      paintWindow(state.selected, Math.max(0, list.length - FEED_PAGE_SIZE), list.length);
    }
    state.followLatest = true;
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
    state.pinnedTop = dom.chatFeed.scrollTop;
    meta.unseen.clear();
    updateJump(meta);
  }

  // Keep the same first visible message at the same pixel even when the opposite
  // end is evicted and the total scroll height barely changes.
  function captureAnchor() {
    var top = dom.chatFeed.getBoundingClientRect().top;
    for (var card of state.feedNodeMap.values()) {
      var rect = card.getBoundingClientRect();
      if (rect.bottom > top) return { card: card, offset: rect.top - top };
    }
  }

  function restoreAnchor(anchor) {
    if (!anchor || !anchor.card.isConnected) return;
    var top = dom.chatFeed.getBoundingClientRect().top;
    dom.chatFeed.scrollTop += anchor.card.getBoundingClientRect().top - top - anchor.offset;
  }

  // The cached list can extend past either end of the mounted [start, end) range.
  function paintWindow(name, start, end) {
    var meta = getFeedMeta(name);
    var list = state.feeds.get(name);
    var rows = list.slice(start, end);
    var keys = new Set(rows.map(messageKey));
    state.feedNodeMap.forEach(function (card, key) {
      if (!keys.has(key)) card.remove();
    });
    var next = new Map();
    var cursor = dom.chatFeed.querySelector('.msg-card');
    rows.forEach(function (msg) {
      var key = messageKey(msg);
      var card = state.feedNodeMap.get(key);
      if (!card) {
        card = createMessageElement(msg, name, meta.tail === msg);
        dom.chatFeed.insertBefore(card, cursor);
      } else {
        cursor = card.nextElementSibling;
      }
      next.set(key, card);
    });
    state.feedNodeMap = next;
    meta.start = start;
    meta.end = end;
    meta.detached = end < list.length;
    meta.hasMore = start > 0 || meta.serverMore;
    ensureOlderControl(name);
  }

  function clearStreamTimers() {
    if (state.streamTimer) { window.clearTimeout(state.streamTimer); state.streamTimer = null; }
    if (state.streamRaf) { window.cancelAnimationFrame(state.streamRaf); state.streamRaf = null; }
  }

  function announceMessage(name, msg) {
    if (name !== state.selected) return;
    var author = name === MANAGER_KEY ? 'Manager' : name;
    var line = procCell('', (normalizeRole(msg.role) === 'user' ? 'You' : author) + ': ' + extractMessageText(msg));
    feedLive.appendChild(line);
    while (feedLive.childElementCount > 10) feedLive.firstChild.remove();
  }

  function finishTail(name) {
    var meta = state.feedMeta.get(name);
    if (!meta || !meta.tail) return;
    window.clearTimeout(meta.tailTimer);
    var msg = meta.tail;
    meta.tail = null;
    if (name !== state.selected) return;
    if (meta.tailIsNew) announceMessage(name, msg);
    scheduleStreamUpdate(msg, false);
  }

  function flushStreamUpdates() {
    clearStreamTimers();
    if (!state.streamPending.size) return;
    state.streamLastFlush = performance.now();
    var name = state.selected;
    var entries = Array.from(state.streamPending.values());
    state.streamPending.clear();
    if (!name || !state.feeds.has(name)) return;
    var meta = getFeedMeta(name);
    var list = state.feeds.get(name);
    // Measure before any writes, including for a scroll that has not fired yet.
    var follow = !meta.detached &&
      (dom.chatFeed.clientHeight ? isNearBottom(dom.chatFeed) : state.followLatest);
    var anchor = follow ? null : captureAnchor();
    entries.forEach(function (entry) {
      var key = messageKey(entry.msg);
      if (entry.fresh && !follow) meta.unseen.add(key);
      var card = state.feedNodeMap.get(key);
      if (card) updateMessageElement(card, entry.msg, name, entry.msg === meta.tail);
    });
    if (meta.end < list.length && (follow || (!meta.detached && list.length - meta.start <= FEED_WINDOW))) {
      dom.chatFeed.querySelector('.feed-empty')?.remove();
      dom.chatFeed.setAttribute('aria-busy', 'false');
      paintWindow(name, Math.max(meta.start, list.length - FEED_WINDOW), list.length);
    }
    meta.detached = meta.end < list.length;
    if (follow) scrollFeedToBottom();
    else {
      state.followLatest = false;
      restoreAnchor(anchor);
      updateJump(meta);
    }
  }

  function scheduleStreamUpdate(msg, fresh) {
    var key = messageKey(msg);
    var pending = state.streamPending.get(key);
    state.streamPending.set(key, { msg: msg, fresh: fresh || (pending && pending.fresh) });
    if (state.streamTimer || state.streamRaf) return;
    var elapsed = performance.now() - state.streamLastFlush;
    var wait = Math.max(0, STREAM_THROTTLE_MS - elapsed);
    if (wait <= 4) {
      state.streamRaf = window.requestAnimationFrame(flushStreamUpdates);
    } else {
      state.streamTimer = window.setTimeout(function () {
        state.streamTimer = null;
        state.streamRaf = window.requestAnimationFrame(flushStreamUpdates);
      }, wait);
    }
  }

  function ensureOlderControl(agentName) {
    var meta = getFeedMeta(agentName);
    var existing = dom.chatFeed.querySelector('.feed-load-older');
    if (!meta.hasMore) {
      if (existing) existing.remove();
      return;
    }
    if (!existing) {
      existing = document.createElement('div');
      existing.className = 'feed-load-older';
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-secondary btn-sm';
      btn.addEventListener('click', function () { loadOlderMessages(agentName); });
      existing.appendChild(btn);
      dom.chatFeed.insertBefore(existing, dom.chatFeed.firstChild);
    }
    var button = existing.querySelector('button');
    if (button) {
      button.disabled = meta.loadingOlder;
      button.textContent = meta.loadingOlder ? 'Loading older messages…' : 'Load older messages';
    }
  }

  function renderFullFeed(agentName, preservePosition) {
    clearStreamTimers();
    state.streamPending.clear();
    var position = dom.chatFeed.scrollTop;
    var follow = !preservePosition || (state.followLatest && !readerMovedUp());
    state.renderedFeed = agentName;
    state.feedNodeMap.clear();
    dom.chatFeed.setAttribute('aria-busy', 'false');
    dom.chatFeed.textContent = '';
    var list = state.feeds.get(agentName) || [];
    if (list.length === 0) {
      var empty = document.createElement('div');
      empty.className = 'feed-empty';
      if (agentName === MANAGER_KEY) {
        empty.classList.add('feed-welcome');
        var hello = document.createElement('h2');
        hello.textContent = 'How can I help today?';
        var sub = document.createElement('p');
        sub.textContent = 'I\u2019m the Manager. Ask me to start agents, check on them, or hand out work.';
        var examples = document.createElement('div');
        examples.className = 'example-list';
        ['Start an agent that reviews this project and lists the riskiest code.', 'What is each of my agents doing right now?', 'Create two agents: one to write tests and one to update the docs.'].forEach(function (prompt) {
          var chip = document.createElement('button');
          chip.type = 'button';
          chip.className = 'example-btn';
          chip.textContent = prompt;
          chip.addEventListener('click', function () {
            dom.composerInput.value = prompt;
            resizeComposer();
            dom.composerInput.focus();
          });
          examples.appendChild(chip);
        });
        empty.appendChild(hello);
        empty.appendChild(sub);
        empty.appendChild(examples);
        dom.chatFeed.appendChild(empty);
        dom.jumpLatestBtn.hidden = true;
        return;
      }
      empty.textContent = state.agents.get(agentName) && normalizeStatus(state.agents.get(agentName).status) === 'stopped' ? 'This stopped agent has no messages. Create a new agent to start a task.' : 'No messages yet. Describe a task below and select Send to begin.';
      dom.chatFeed.appendChild(empty);
      dom.jumpLatestBtn.hidden = true;
      return;
    }

    var meta = getFeedMeta(agentName);
    paintWindow(agentName, Math.max(0, list.length - FEED_PAGE_SIZE), list.length);
    if (follow) scrollFeedToBottom();
    else {
      state.followLatest = false;
      dom.chatFeed.scrollTop = position;
      updateJump(meta);
    }
  }

  function uniqueMessages(items, known) {
    var ids = new Set((known || []).map(messageKey));
    return items.filter(function (item) {
      if (!item || ids.has(messageKey(item))) return false;
      ids.add(messageKey(item));
      return true;
    });
  }

  function feedUrl(name) {
    var path = name === MANAGER_KEY ? '/api/manager' : '/api/agents/' + encodeURIComponent(name) + '/feed';
    return path + '?limit=' + FEED_PAGE_SIZE;
  }

  async function loadOlderMessages(name) {
    if (!name || state.selected !== name) return;
    var meta = getFeedMeta(name);
    if (meta.loadingOlder || !meta.hasMore) return;
    var list = state.feeds.get(name);
    meta.loadingOlder = true;
    ensureOlderControl(name);
    try {
      var added = 0;
      if (!meta.start && meta.serverMore && list.length && list[0].id != null) {
        var url = feedUrl(name) + '&before=' + encodeURIComponent(String(list[0].id));
        var feed = await apiFetch(url);
        if (state.selected !== name || state.feeds.get(name) !== list) return;
        var raw = Array.isArray(feed) ? feed : feed.messages || [];
        var fresh = uniqueMessages(raw, list);
        added = fresh.length;
        meta.serverMore = added > 0 && (feed.has_more ?? raw.length === FEED_PAGE_SIZE);
        list.unshift(...fresh);
        // The reader may have returned to latest while this page was in flight.
        // Cache it without evicting any of the rows now in view.
        if (meta.start || dom.chatFeed.scrollTop >= 180) {
          meta.start += added;
          meta.end += added;
          meta.hasMore = meta.start > 0 || meta.serverMore;
          return;
        }
      }
      var anchor = captureAnchor();
      var start = Math.max(0, meta.start + added - FEED_PAGE_SIZE);
      var end = Math.min(meta.end + added, start + FEED_WINDOW);
      paintWindow(name, start, end);
      restoreAnchor(anchor);
      state.followLatest = end === list.length && isNearBottom(dom.chatFeed);
      updateJump(meta);
    } catch (err) {
      if (!(err instanceof AuthError)) showToast('Could not load older messages. ' + err.message, 'error');
    } finally {
      meta.loadingOlder = false;
      if (state.selected === name) ensureOlderControl(name);
    }
  }

  function showFeedState(message, loading, retryName) {
    state.feedNodeMap.clear();
    dom.chatFeed.textContent = '';
    dom.chatFeed.setAttribute('aria-busy', loading ? 'true' : 'false');
    var box = document.createElement('div');
    box.className = 'feed-empty' + (loading ? ' feed-loading' : '');
    box.setAttribute('role', 'status');
    var text = document.createElement('p');
    text.textContent = message;
    box.appendChild(text);
    if (retryName) {
      var retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn btn-secondary';
      retry.textContent = 'Try loading messages again';
      retry.addEventListener('click', function () { selectAgent(retryName); });
      box.appendChild(retry);
    }
    dom.chatFeed.appendChild(box);
    dom.jumpLatestBtn.hidden = true;
  }

  function appendMessageToFeed(name, msg) {
    var request = state.feedRequests.get(name);
    if (request) request.events.set(messageKey(msg), msg);
    if (!state.feeds.has(name)) state.feeds.set(name, []);
    var list = state.feeds.get(name);
    var key = messageKey(msg);
    var index = list.length - 1;
    while (index >= 0 && messageKey(list[index]) !== key) index--;
    var fresh = index < 0;
    // Only live task events count. History and repeated socket IDs never dispatch.
    if (sceneActive && fresh && name !== MANAGER_KEY && msg.role === 'user') {
      sceneController?.dispatch(name);
    }
    if (fresh) list.push(msg);
    else list[index] = msg;
    if (dom.officePanel.open) {
      document.dispatchEvent(new CustomEvent('crewtop-message', { detail: {
        name: name === MANAGER_KEY ? 'manager' : name, role: normalizeRole(msg.role), text: extractMessageText(msg), fresh: fresh
      } }));
    }

    if (state.selected !== name) {
      if (fresh) {
        state.unread.set(name, (state.unread.get(name) || 0) + 1);
        if (name === MANAGER_KEY) renderManager();
        else scheduleSidebar(false);
      }
      return;
    }

    var meta = getFeedMeta(name);
    var role = normalizeRole(msg.role);
    // A queued user message can arrive while the previous reply is still growing.
    if (meta.tail && role !== 'user' && (fresh || role === 'agent' && messageKey(meta.tail) !== key)) {
      finishTail(name);
    }
    if (role === 'agent') {
      meta.tailIsNew = fresh || Boolean(meta.tail && meta.tailIsNew);
      meta.tail = msg;
      window.clearTimeout(meta.tailTimer);
      var agent = name === MANAGER_KEY ? state.manager : state.agents.get(name);
      // Some providers only send a completed message, with no following state event.
      if (agent?.status !== 'working') {
        meta.tailTimer = window.setTimeout(function () { finishTail(name); }, 500);
      }
    } else if (fresh) announceMessage(name, msg);
    scheduleStreamUpdate(msg, fresh);
  }

  // ------------------------------------------------------------------------
  // Data Loading
  // ------------------------------------------------------------------------
  async function loadMeta() {
    var meta = await apiFetch('/api/meta');
    state.meta = {
      backends: (meta && meta.backends) || {},
      modes: (meta && meta.modes) || {}
    };
    state.metaLoaded = true;
    populateBackendDropdown();
  }

  async function loadAgents() {
    var version = (state.agentRequest || 0) + 1;
    state.agentRequest = version;
    var list;
    try {
      list = await apiFetch('/api/agents' + (state.showStopped || state.statusFilter === 'stopped' ? '?stopped=1' : ''));
    } catch (err) {
      if (version === state.agentRequest) {
        state.agentsError = true;
        if (!state.disconnected && !(err instanceof AuthError)) showDashboardError(err);
        renderSidebar();
      }
      throw err;
    }
    if (version !== state.agentRequest) return;
    state.agentsLoaded = true;
    state.agentsError = false;
    var next = new Map();
    (Array.isArray(list) ? list : []).forEach(function (a) {
      if (a && a.name) next.set(String(a.name), a);
    });
    previousStatuses.forEach(function (_, name) {
      if (!next.has(name)) {
        previousStatuses.delete(name);
        reasons.delete(name);
      }
    });
    state.agents = next;
    decisions.forEach(function (request, id) {
      if (request.refreshFailed) decisions.delete(id);
    });

    if (state.selected && state.selected !== MANAGER_KEY && !state.agents.has(state.selected)) {
      switchDraft(null);
      state.selected = null;
    }
    if (!state.selected && state.managerProbed && (state.manager.available || state.agents.size > 0)) {
      await autoSelect();
    } else {
      renderSidebar();
      renderManager();
      renderActiveHeader();
    }
  }

  function loadFeed(name) {
    var pending = state.feedRequests.get(name);
    if (pending) return pending.promise;
    var request = { events: new Map() };
    request.promise = fetchLatest(name, request);
    return request.promise;
  }

  async function fetchLatest(name, request) {
    state.feedRequests.set(name, request);
    try {
      var feed = await apiFetch(feedUrl(name));
      if (state.feedRequests.get(name) !== request) return;
      var items = Array.isArray(feed) ? feed.slice() : (feed && Array.isArray(feed.messages) ? feed.messages.slice() : []);
      var rawLen = items.length;
      items = uniqueMessages(items);
      request.events.forEach(function (msg) {
        var idx = items.findIndex(function (item) { return msg.id != null && item.id != null && String(item.id) === String(msg.id); });
        if (idx >= 0) items[idx] = msg;
        else if (msg.id != null || !items.some(function (item) { return item.role === msg.role && item.ts === msg.ts && extractMessageText(item) === extractMessageText(msg); })) items.push(msg);
      });
      var meta = getFeedMeta(name);
      var cached = state.feeds.get(name);
      if (meta.tail) {
        // A reconnect may replace the object or miss the final status event.
        var tailKey = messageKey(meta.tail);
        var snapshot = items.find(function (item) { return messageKey(item) === tailKey; });
        if (snapshot) meta.tail = snapshot;
        var agent = name === MANAGER_KEY ? state.manager : state.agents.get(name);
        if (agent?.status !== 'working' || !snapshot) finishTail(name);
      }
      if (state.selected === name && cached?.length && state.feedNodeMap.size &&
          (!state.followLatest || readerMovedUp())) {
        // A reconnect must not replace the history the reader is inspecting.
        var latest = uniqueMessages(items, cached);
        // Catch edits to a streamed reply that completed during the disconnect.
        var updates = new Map(items.map(function (item) { return [messageKey(item), item]; }));
        cached.forEach(function (old, index) {
          var updated = updates.get(messageKey(old));
          if (updated && (old.text !== updated.text || old.role !== updated.role)) {
            cached[index] = updated;
            scheduleStreamUpdate(updated, false);
          }
        });
        cached.push(...latest);
        meta.detached = meta.end < cached.length;
        latest.forEach(function (msg) { meta.unseen.add(messageKey(msg)); });
        state.followLatest = false;
        updateJump(meta);
        return;
      }
      state.feeds.set(name, items);
      meta.serverMore = items[0]?.id != null &&
        (feed?.has_more ?? rawLen === FEED_PAGE_SIZE);
      meta.start = meta.end = 0;
      meta.detached = false;
      if (state.agents.get(name)?.status === 'error') {
        updateReason(name, items);
        refreshDecisions();
      }
      if (state.selected === name) renderFullFeed(name, true);
    } finally {
      if (state.feedRequests.get(name) === request) state.feedRequests.delete(name);
    }
  }

  async function loadUsage() {
    var usage = await apiFetch('/api/usage');
    if (usage && typeof usage === 'object') {
      state.usage = usage;
      renderUsage();
    }
  }

  async function autoSelect() {
    if (state.selected) return;
    if (state.manager.available) await selectAgent(MANAGER_KEY, true);
    else if (state.agents.size > 0) await selectAgent(state.agents.keys().next().value, true);
  }


  // ------------------------------------------------------------------------
  // Remaining usage (GET /api/quota + WS {type:'quota'}). Hidden when the endpoint is missing.
  // Mock data: open the panel with ?mockquota=1 while the endpoint is being built.
  // ------------------------------------------------------------------------
  var QUOTA_ORDER = [['claude', 'Claude'], ['codex', 'Codex'], ['agy', 'Gemini']];
  var quota = { providers: null, hidden: false };

  function quotaMock() {
    var now = Math.floor(Date.now() / 1000);
    return { providers: [
      { backend: 'claude', available: true, updated_at: now - 90, note: '', windows: [
        { label: '5-hour session', used_pct: 62, remaining_pct: 38, resets_at: now + 5400 },
        { label: 'Weekly', used_pct: 91, remaining_pct: 9, resets_at: now + 3 * 86400 } ] },
      { backend: 'codex', available: true, updated_at: now - 400, note: '', windows: [
        { label: 'Weekly', used_pct: 80, remaining_pct: 20, resets_at: now + 86400 } ] },
      { backend: 'agy', available: false, updated_at: null, note: 'Quota is not reported for this provider.', windows: [] }
    ] };
  }

  function pctLeft(w) {
    var v = w && (knownNumber(w.remaining_pct) ? w.remaining_pct : (knownNumber(w.used_pct) ? 100 - w.used_pct : null));
    return v == null ? null : Math.max(0, Math.min(100, Math.round(v)));
  }
  function quotaLevel(p) { return p == null ? 'none' : p < 10 ? 'critical' : p < 25 ? 'warning' : 'ok'; }
  function quotaTight(entry) {
    if (!entry || entry.available === false || !Array.isArray(entry.windows)) return null;
    var best = null;
    entry.windows.forEach(function (w) { var p = pctLeft(w); if (p != null && (best == null || p < best.pct)) best = { pct: p, win: w }; });
    return best;
  }
  function quotaRelative(sec) {
    var diff = Math.round(sec - Date.now() / 1000), abs = Math.abs(diff);
    var t = abs < 60 ? 'under a minute' : abs < 3600 ? Math.floor(abs / 60) + ' min' : abs < 86400 ? Math.floor(abs / 3600) + ' h ' + Math.floor(abs % 3600 / 60) + ' min' : Math.floor(abs / 86400) + ' d ' + Math.floor(abs % 86400 / 3600) + ' h';
    return diff >= 0 ? 'in ' + t : t + ' ago';
  }
  function quotaTime(sec) {
    return knownNumber(sec) ? quotaRelative(sec) + ' (' + new Date(sec * 1000).toLocaleString() + ')' : 'unknown';
  }
  function quotaEntries() {
    var list = (quota.providers || []).slice();
    var rows = QUOTA_ORDER.map(function (pair) {
      var i = list.findIndex(function (p) { return p && p.backend === pair[0]; });
      return { name: pair[1], entry: i >= 0 ? list.splice(i, 1)[0] : null };
    });
    list.forEach(function (p) { if (p && p.backend) rows.push({ name: String(p.backend), entry: p }); });
    return rows;
  }
  function quotaBar(pct) {
    var bar = document.createElement('span');
    bar.className = 'quota-bar';
    bar.setAttribute('aria-hidden', 'true');
    var fill = document.createElement('span');
    fill.style.width = (pct == null ? 0 : pct) + '%';
    bar.appendChild(fill);
    return bar;
  }
  function quotaText(pct) { return pct == null ? 'No data' : pct + '% left' + (pct < 10 ? ' · critical' : pct < 25 ? ' · low' : ''); }

  function renderQuota() {
    var show = !quota.hidden && quota.providers;
    ['sidebar-quota', 'usage-quota'].forEach(function (id) {
      var box = document.getElementById(id);
      box.hidden = !show;
      box.textContent = '';
      if (!show) return;
      var title = document.createElement('h2');
      title.textContent = 'Remaining usage';
      box.appendChild(title);
      quotaEntries().forEach(function (row) {
        var tight = quotaTight(row.entry);
        var pct = tight ? tight.pct : null;
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'quota-row';
        btn.setAttribute('data-level', quotaLevel(pct));
        btn.setAttribute('aria-haspopup', 'dialog');
        var note = row.entry && row.entry.note ? String(row.entry.note) : '';
        btn.title = tight ? row.name + ': ' + tight.win.label + '. Select for all windows.' : note || 'No data';
        btn.setAttribute('aria-label', row.name + ', ' + quotaText(pct) + (pct == null && note ? '. ' + note : '') + '. Show details');
        var nm = document.createElement('span'); nm.className = 'quota-name'; nm.textContent = row.name;
        var tx = document.createElement('span'); tx.className = 'quota-pct'; tx.textContent = quotaText(pct);
        btn.appendChild(nm); btn.appendChild(quotaBar(pct)); btn.appendChild(tx);
        if (pct == null && note) {
          var nt = document.createElement('span'); nt.className = 'quota-note'; nt.textContent = note;
          btn.appendChild(nt);
        }
        btn.addEventListener('click', openQuotaDetails);
        box.appendChild(btn);
      });
    });
    if (!dom.quotaModal.hidden) renderQuotaDetails();
  }

  function renderQuotaDetails() {
    var root = document.getElementById('quota-details');
    root.textContent = '';
    quotaEntries().forEach(function (row) {
      var sec = document.createElement('section');
      sec.className = 'quota-block';
      var h = document.createElement('h3'); h.textContent = row.name; sec.appendChild(h);
      var e = row.entry, wins = e && e.available !== false && Array.isArray(e.windows) ? e.windows.filter(function (w) { return pctLeft(w) != null; }) : [];
      if (!wins.length) {
        var none = document.createElement('p'); none.className = 'quota-none';
        none.textContent = 'No data' + (e && e.note ? '. ' + e.note : '');
        sec.appendChild(none);
      }
      wins.forEach(function (w) {
        var p = pctLeft(w), item = document.createElement('div');
        item.className = 'quota-win'; item.setAttribute('data-level', quotaLevel(p));
        var top = document.createElement('div'); top.className = 'quota-win-top';
        var l = document.createElement('span'); l.textContent = w.label || 'Window';
        var v = document.createElement('strong'); v.textContent = quotaText(p);
        top.appendChild(l); top.appendChild(v);
        var reset = document.createElement('div'); reset.className = 'field-hint';
        reset.textContent = 'Resets ' + quotaTime(w.resets_at);
        item.appendChild(top); item.appendChild(quotaBar(p)); item.appendChild(reset);
        sec.appendChild(item);
      });
      if (wins.length && e.note) { var n = document.createElement('p'); n.className = 'field-hint'; n.textContent = e.note; sec.appendChild(n); }
      var up = document.createElement('p'); up.className = 'field-hint';
      up.textContent = 'Last updated: ' + (e && knownNumber(e.updated_at) ? quotaTime(e.updated_at) : 'unknown');
      sec.appendChild(up);
      root.appendChild(sec);
    });
  }

  function openQuotaDetails() {
    if (currentModal()) return;
    renderQuotaDetails();
    openModal(dom.quotaModal, dom.quotaModal.querySelector('button'));
  }

  function acceptQuota(data) {
    if (!data || !Array.isArray(data.providers)) return;
    quota.providers = data.providers;
    quota.hidden = false;
    renderQuota();
  }

  async function loadQuota() {
    if (new URLSearchParams(location.search).has('mockquota')) { acceptQuota(quotaMock()); return; }
    try {
      var res = await fetch('/api/quota', { credentials: 'same-origin' });
      if (res.status === 401) { showUnauthorized(); return; }
      if (!res.ok) { quota.hidden = true; renderQuota(); return; } // 404: endpoint not available, hide the display
      acceptQuota(await res.json());
    } catch (_) { quota.hidden = true; renderQuota(); }
  }

  async function probeManager() {
    try {
      await probeManagerOnce();
    } finally {
      state.managerProbed = true;
      await autoSelect();
    }
  }

  async function probeManagerOnce() {
    try {
      var res = await fetch(feedUrl(MANAGER_KEY), { credentials: 'same-origin' });
      if (res.status === 401) {
        showUnauthorized();
        return;
      }
      if (res.status === 404 || res.status === 405 || res.status === 501) {
        state.manager.available = false;
        renderManager();
        return;
      }
      if (res.ok) {
        state.manager.available = true;
        try {
          var payload = await res.json();
          if (Array.isArray(payload)) {
            state.feeds.set(MANAGER_KEY, payload);
          } else if (payload && typeof payload === 'object') {
            if (Array.isArray(payload.messages)) state.feeds.set(MANAGER_KEY, payload.messages);
            if (payload.status) state.manager.status = payload.status;
            if (payload.name) state.manager.name = payload.name;
          }
        } catch (_) {}
        renderManager();
      }
    } catch (_) {
      state.manager.available = false;
      renderManager();
    }
  }

  function switchDraft(name) {
    if (state.selected === name) return;
    if (state.selected) drafts.set(state.selected, { text: dom.composerInput.value, files: state.attachments.composer });
    var draft = drafts.get(name);
    dom.composerInput.value = draft ? draft.text : '';
    state.attachments.composer = draft ? draft.files : [];
    drafts.delete(name);
    renderAttachments('composer');
  }

  async function selectAgent(name, background, keepFocus) {
    if (!name) return;
    if (name !== MANAGER_KEY && !state.agents.has(name)) return;
    if (!background) setView('agents');
    var changed = state.selected !== name || state.renderedFeed !== name;
    if (changed && state.selected) {
      var previous = getFeedMeta(state.selected);
      window.clearTimeout(previous.tailTimer);
      previous.tail = null;
    }
    switchDraft(name);
    state.selected = name;
    if (changed) {
      clearStreamTimers();
      state.streamPending.clear();
      state.followLatest = true;
      state.pinnedTop = 0;
      getFeedMeta(name).unseen.clear();
      feedLive.replaceChildren();
    }
    state.unread.delete(name);
    renderSidebar();
    renderManager();
    renderActiveHeader();
    if (changed) {
      state.renderedFeed = name;
      if (state.feeds.has(name)) renderFullFeed(name);
      else showFeedState('Loading conversation…', true);
    }
    if (changed) resizeComposer();
    if (!background && !keepFocus && state.agents.get(name)?.status !== 'waiting' && !document.getElementById('app-shell').inert && !dom.composerInput.disabled) dom.composerInput.focus();

    try {
      await loadFeed(name);
      markPanelReady();
    } catch (err) {
      if (!(err instanceof AuthError)) {
        if (state.selected === name && !(state.feeds.get(name) || []).length) showFeedState('Could not load messages. ' + err.message, false, name);
        else showToast('Could not refresh messages. ' + err.message, 'error');
      }
    }
  }

  // ------------------------------------------------------------------------
  // WebSocket Stream with Exponential Backoff
  // ------------------------------------------------------------------------
  var offlineBanner = document.createElement('div');
  offlineBanner.className = 'dashboard-notice offline-banner';
  offlineBanner.hidden = true;
  var offlineText = procCell('', '');
  offlineText.setAttribute('role', 'status');
  var retrySocket = document.createElement('button');
  retrySocket.type = 'button';
  retrySocket.className = 'btn btn-secondary';
  retrySocket.textContent = 'Retry now';
  offlineBanner.append(offlineText, retrySocket);
  dom.dashboardNotice.before(offlineBanner);
  var countdown;
  retrySocket.addEventListener('click', function () {
    window.clearTimeout(state.wsReconnectTimer);
    connectWebSocket();
  });

  function showDashboardError(error) {
    dom.dashboardNotice.hidden = false;
    dom.dashboardNotice.dataset.tone = 'error';
    dom.dashboardNoticeText.textContent = 'Some workspace data could not be loaded. ' + error.message;
    dom.dashboardRetry.hidden = false;
  }

  function setDisconnected(offline) {
    state.disconnected = offline;
    offlineBanner.hidden = !offline;
    document.querySelectorAll('input, select, textarea, .new-agent-btn, #stage-new-agent-btn, #empty-new-agent-btn, ' +
      '#create-agent-submit, #modal-attach-btn, #confirm-remove-btn, #workspace-switch-btn, #ws-switch-submit, ' +
      '#ws-fp-use-btn, .attach-remove, .example-btn').forEach(function (control) {
      if (offline && !control.disabled) {
        control.dataset.offline = 'true';
        control.disabled = true;
      } else if (!offline && control.dataset.offline) {
        delete control.dataset.offline;
        control.disabled = false;
      }
    });
    refreshDecisions();
  }

  // Wait for a paint after both the selected feed and socket are usable.
  var readyPending = false;
  function panelUsable() {
    return state.agentsLoaded && state.selected && state.feeds.has(state.selected) &&
      dom.chatFeed.getAttribute('aria-busy') === 'false' && !dom.composerInput.disabled &&
      state.ws?.readyState === WebSocket.OPEN && !state.disconnected && !state.unauthorized;
  }

  function markPanelReady() {
    if (readyPending || !panelUsable()) return;
    readyPending = true;
    window.requestAnimationFrame(function () {
      window.requestAnimationFrame(function () {
        if (panelUsable()) performance.mark('panel-ready');
        else readyPending = false;
      });
    });
  }

  function connectWebSocket() {
    if (state.unauthorized) return;
    if (state.ws && (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    window.clearInterval(countdown);
    retrySocket.disabled = true;
    offlineText.textContent = 'Reconnecting...';
    var proto = window.location.protocol === 'https:' ? 'wss://' : 'ws://';
    var url = proto + window.location.host + '/ws';
    setWsPill('connecting', state.wsHasConnectedOnce ? 'Reconnecting' : 'Connecting');

    var ws;
    try {
      ws = new WebSocket(url);
    } catch (_) {
      scheduleWsReconnect();
      return;
    }
    state.ws = ws;

    ws.addEventListener('open', async function () {
      if (state.ws !== ws || state.unauthorized) return;
      if (state.disconnected) {
        offlineText.textContent = 'Connected. Refreshing workspace...';
        try {
          await refreshAllAfterReconnect();
        } catch (error) {
          if (state.ws === ws && !state.unauthorized) {
            showToast('Could not refresh the workspace. ' + error.message, 'error');
            ws.close();
          }
          return;
        }
        if (state.ws !== ws || ws.readyState !== WebSocket.OPEN || state.unauthorized) return;
        setDisconnected(false);
      }
      state.wsHasConnectedOnce = true;
      state.wsAttempt = 0;
      setWsPill('open', 'Live');
      markPanelReady();
    });

    ws.addEventListener('message', function (ev) {
      var data;
      try {
        data = JSON.parse(ev.data);
      } catch (_) {
        return;
      }
      handleWsEvent(data);
    });

    ws.addEventListener('close', function (ev) {
      if (state.ws !== ws) return;
      state.ws = null;
      if (ev.code === 4001 || ev.code === 4401) {
        showUnauthorized();
        return;
      }
      if (!state.unauthorized) {
        setWsPill('closed', 'Offline');
        scheduleWsReconnect();
      }
    });

    ws.addEventListener('error', function () {
      // 'close' event follows and handles reconnection
    });
  }

  function scheduleWsReconnect() {
    if (state.unauthorized) return;
    if (state.wsReconnectTimer) window.clearTimeout(state.wsReconnectTimer);
    var delay = Math.min(30000, 1000 * Math.pow(2, state.wsAttempt)) + Math.floor(Math.random() * 400);
    state.wsAttempt = Math.min(state.wsAttempt + 1, 6);
    setWsPill('connecting', 'Reconnecting');
    setDisconnected(true);
    retrySocket.disabled = false;
    if (document.hidden) return;
    var deadline = Date.now() + delay;
    function tick() {
      offlineText.textContent = 'Disconnected. Retrying in ' + Math.max(1, Math.ceil((deadline - Date.now()) / 1000)) + 's.';
    }
    tick();
    window.clearInterval(countdown);
    countdown = window.setInterval(tick, 1000);
    state.wsReconnectTimer = window.setTimeout(function () {
      state.wsReconnectTimer = null;
      if (!document.hidden) connectWebSocket();
    }, delay);
  }

  async function refreshAllAfterReconnect() {
    var tasks = [loadAgents(), loadQuota(), loadWorkspace(), loadStats()];
    if (state.view === 'usage') tasks.push(loadUsage());
    if (state.view === 'skills') tasks.push(loadSkills());
    if (state.changesOpen) tasks.push(loadChanges());
    await Promise.all(tasks);
    if (state.selected === MANAGER_KEY || state.agents.has(state.selected)) await loadFeed(state.selected);
  }

  function handleWsEvent(ev) {
    if (!ev || typeof ev !== 'object') return;
    if (ev.type === 'quota' && ev.quota) { acceptQuota(ev.quota); return; }
    if (ev.type === 'stats' && ev.stats) {
      state.statsRevision += 1;
      acceptStats(ev.stats);
      return;
    }

    if (ev.type === 'agent' && ev.agent && ev.agent.name) {
      var name = String(ev.agent.name);
      if (state.manager.available && name.toLowerCase() === String(state.manager.name || 'manager').toLowerCase()) {
        Object.assign(state.manager, ev.agent);
        if (state.manager.status !== 'working') finishTail(MANAGER_KEY);
        renderManager();
        if (state.selected === MANAGER_KEY) {
          renderActiveHeader();
        }
        return;
      }
      var prev = state.agents.get(name) || {};
      var updated = Object.assign({}, prev, ev.agent);
      if (updated.status !== 'waiting' || (ev.agent.status === 'waiting' && !ev.agent.waiting_id)) {
        delete updated.waiting_id;
        delete updated.next_mode;
        delete updated.allow_disabled_reason;
      }
      state.agents.set(name, updated);
      if (!state.selected) {
        selectAgent(name, true);
        return;
      }
      if (state.selected === name && updated.status !== 'working') finishTail(name);
      scheduleSidebar(state.selected === name);
      return;
    }

    if (ev.type === 'message' && ev.name && ev.msg) {
      var msgTarget = String(ev.name);
      if (state.manager.available && msgTarget.toLowerCase() === String(state.manager.name || 'manager').toLowerCase() && !state.agents.has(msgTarget)) {
        msgTarget = MANAGER_KEY;
      }
      if (ev.msg.role === 'error' && state.agents.get(msgTarget)?.status === 'error') {
        updateReason(msgTarget, [ev.msg]);
        refreshDecisions();
      }
      appendMessageToFeed(msgTarget, ev.msg);
      return;
    }

    if (ev.type === 'removed' && ev.name) {
      removeAgentFromState(String(ev.name));
      return;
    }

    if (ev.type === 'usage' && ev.usage) {
      state.usage = ev.usage;
      if (state.view === 'usage') renderUsage();
      return;
    }

    if (ev.type === 'workspace' && ev.workspace) {
      acceptWorkspace(ev.workspace);
      return;
    }

    if (ev.type === 'changes' && ev.changes) {
      acceptChanges(ev.changes);
    }
  }

  function removeAgentFromState(name) {
    previousStatuses.delete(name);
    reasons.delete(name);
    drafts.delete(name);
    state.agents.delete(name);
    state.feeds.delete(name);
    window.clearTimeout(state.feedMeta.get(name)?.tailTimer);
    state.feedMeta.delete(name);
    state.unread.delete(name);
    state.feedRequests.delete(name);
    if (state.selected === name) {
      var nextKey = state.agents.size > 0 ? state.agents.keys().next().value : null;
      switchDraft(null);
      drafts.delete(name);
      state.selected = null;
      renderSidebar();
      renderActiveHeader();
      if (nextKey) {
        selectAgent(nextKey, true);
      }
    } else {
      renderSidebar();
    }
  }

  function syncBackgroundTimers() {
    var hidden = document.hidden;
    document.documentElement.classList.toggle('is-hidden-tab', hidden);
    var active = !hidden && !state.unauthorized;

    if (active && state.view === 'usage') {
      if (!state.usageTimer) {
        state.usageTimer = window.setInterval(function () {
          if (!document.hidden && !state.unauthorized && state.view === 'usage') {
            loadUsage().catch(function () {});
            if (Date.now() - state.statsUpdated > 10000) loadStats();
          }
        }, 5000);
      }
      if (!state.clockTimer) {
        state.clockTimer = window.setInterval(function () {
          if (!document.hidden && state.view === 'usage') tickClock();
        }, 1000);
      }
    } else {
      if (state.usageTimer) { window.clearInterval(state.usageTimer); state.usageTimer = null; }
      if (state.clockTimer) { window.clearInterval(state.clockTimer); state.clockTimer = null; }
    }

    if (active) {
      if (!state.quotaTimer) {
        state.quotaTimer = window.setInterval(function () {
          if (!document.hidden && !quota.hidden && quota.providers) renderQuota();
        }, 30000);
      }
    } else if (state.quotaTimer) {
      window.clearInterval(state.quotaTimer);
      state.quotaTimer = null;
    }
  }

  function startUsagePolling() {
    syncBackgroundTimers();
  }

  function stopBackgroundLoops() {
    window.clearInterval(countdown);
    clearStreamTimers();
    if (state.usageTimer) { window.clearInterval(state.usageTimer); state.usageTimer = null; }
    if (state.clockTimer) { window.clearInterval(state.clockTimer); state.clockTimer = null; }
    if (state.quotaTimer) { window.clearInterval(state.quotaTimer); state.quotaTimer = null; }
    if (state.wsReconnectTimer) {
      window.clearTimeout(state.wsReconnectTimer);
      state.wsReconnectTimer = null;
    }
    if (state.ws) {
      try {
        state.ws.close();
      } catch (_) {}
      state.ws = null;
    }
  }

  // ------------------------------------------------------------------------
  // Modals & Dropdowns
  // ------------------------------------------------------------------------
  function setSelectOptions(selectEl, items, includeDefaultIfEmpty) {
    selectEl.innerHTML = '';
    var list = Array.isArray(items) ? items : [];
    if (list.length === 0 && includeDefaultIfEmpty) {
      var def = document.createElement('option');
      def.value = '';
      def.textContent = 'Default';
      selectEl.appendChild(def);
      return;
    }
    list.forEach(function (val) {
      var opt = document.createElement('option');
      opt.value = val;
      opt.textContent = val === '' ? 'Default' : val;
      selectEl.appendChild(opt);
    });
  }

  function populateBackendDropdown() {
    var backendNames = Object.keys(state.meta.backends || {});
    if (backendNames.length === 0) {
      backendNames = Object.keys(state.meta.modes || {});
    }
    setSelectOptions(dom.fieldBackend, backendNames, true);
    updateDependentDropdowns();
  }

  function updateDependentDropdowns() {
    var backend = dom.fieldBackend.value;
    var models = (state.meta.backends && state.meta.backends[backend]) || [];
    var modes = (state.meta.modes && state.meta.modes[backend]) || [];
    setSelectOptions(dom.fieldModel, models, true);
    setSelectOptions(dom.fieldMode, modes, true);
  }

  function openModal(modalEl, focusEl) {
    state.lastFocusedEl = document.activeElement;
    modalEl.hidden = false;
    syncOverlayAccess();
    if (focusEl) {
      window.setTimeout(function () {
        if (!modalEl.hidden && dom.authOverlay.hidden) focusEl.focus();
      }, 20);
    }
  }

  function closeModal(modalEl) {
    if ((modalEl === dom.newAgentModal && state.creating) || (modalEl === dom.confirmRemoveModal && state.removing)) return;
    if (modalEl === dom.newAgentModal) {
      closeFolderPicker();
      clearAttachments('modal', true);
    }
    modalEl.hidden = true;
    syncOverlayAccess();
    if (state.lastFocusedEl && state.lastFocusedEl.isConnected && !state.lastFocusedEl.disabled && state.lastFocusedEl.getClientRects().length) {
      state.lastFocusedEl.focus();
    } else if (dom.authOverlay.hidden) {
      dom.newAgentBtn.focus();
    }
    state.lastFocusedEl = null;
    if (modalEl === dom.confirmRemoveModal) state.pendingRemoveName = null;
  }

  function openNewAgentModal() {
    if (state.creating) return;
    dom.newAgentError.hidden = true;
    dom.newAgentError.textContent = '';
    dom.newAgentForm.reset();
    dom.fieldCwd.value = '.';
    closeFolderPicker();
    clearAttachments('modal', false);
    ['name', 'backend', 'cwd'].forEach(function (key) { setFieldError(key, ''); });
    populateBackendDropdown();
    openModal(dom.newAgentModal, dom.fieldName);
    if (!state.metaLoaded) {
      dom.createAgentSubmit.disabled = true;
      dom.newAgentError.textContent = 'Loading available providers…';
      dom.newAgentError.hidden = false;
      loadMeta().then(function () { dom.newAgentError.hidden = true; }).catch(function (err) {
        if (!(err instanceof AuthError)) dom.newAgentError.textContent = 'Could not load providers. Close this dialog and try again. ' + err.message;
      }).finally(function () { dom.createAgentSubmit.disabled = !state.metaLoaded || hasUploadingAttachments('modal'); });
    }
  }

  // ------------------------------------------------------------------------
  // Folder Picker (GET /api/fs?path=) + Recent Folders in localStorage
  // ------------------------------------------------------------------------
  var RECENT_FOLDERS_KEY = 'crewtop-recent-folders';

  function getRecentFolders() {
    var merged = [];
    if (state.workspace && Array.isArray(state.workspace.recent)) {
      state.workspace.recent.forEach(function (p) {
        if (typeof p === 'string' && p.trim() && merged.indexOf(p) === -1) merged.push(p);
      });
    }
    try {
      var raw = localStorage.getItem(RECENT_FOLDERS_KEY);
      var list = raw ? JSON.parse(raw) : [];
      if (Array.isArray(list)) {
        list.forEach(function (p) {
          if (typeof p === 'string' && p.trim() && merged.indexOf(p) === -1) merged.push(p);
        });
      }
    } catch (_) {}
    return merged.slice(0, 10);
  }

  function saveRecentFolder(folderPath) {
    var clean = String(folderPath || '').trim();
    if (!clean || clean === '.') return;
    try {
      var list = getRecentFolders().filter(function (p) { return p !== clean; });
      list.unshift(clean);
      localStorage.setItem(RECENT_FOLDERS_KEY, JSON.stringify(list.slice(0, 8)));
    } catch (_) {}
  }

  function parseBreadcrumb(pathStr) {
    var raw = String(pathStr || '').trim();
    if (!raw) return [];
    var isWin = /^[a-zA-Z]:[\\/]/.test(raw) || raw.indexOf('\\') !== -1;
    var sep = isWin ? '\\' : '/';
    if (/^[a-zA-Z]:[\\/]?$/.test(raw)) {
      var root = raw.slice(0, 2) + '\\';
      return [{ label: root, path: root }];
    }
    if (isWin && /^[a-zA-Z]:/.test(raw)) {
      var drive = raw.slice(0, 2) + '\\';
      var rest = raw.slice(2).replace(/^[\\/]+/, '').split(/[\\/]+/).filter(Boolean);
      var segs = [{ label: drive, path: drive }];
      var acc = drive;
      rest.forEach(function (part) {
        acc = acc.endsWith('\\') ? acc + part : acc + '\\' + part;
        segs.push({ label: part, path: acc });
      });
      return segs;
    }
    if (raw.startsWith('/')) {
      var parts = raw.split('/').filter(Boolean);
      var out = [{ label: '/', path: '/' }];
      var cur = '';
      parts.forEach(function (part) {
        cur += '/' + part;
        out.push({ label: part, path: cur });
      });
      return out;
    }
    var relParts = raw.split(/[\\/]+/).filter(Boolean);
    var relOut = [];
    var relAcc = '';
    relParts.forEach(function (part, idx) {
      relAcc = idx === 0 ? part : relAcc + sep + part;
      relOut.push({ label: part, path: relAcc });
    });
    return relOut;
  }

  function renderFolderPicker() {
    var fp = state.folderPicker;
    dom.folderPicker.hidden = !fp.open;
    dom.cwdBrowseBtn.setAttribute('aria-expanded', fp.open ? 'true' : 'false');
    if (!fp.open) return;

    dom.fpUpBtn.disabled = fp.loading || !fp.parent || fp.parent === fp.path;
    dom.fpUseBtn.disabled = fp.loading || !fp.path;
    dom.fpCurrent.textContent = fp.path || '';
    dom.fpCurrent.title = fp.path || '';

    // Breadcrumb
    dom.fpBreadcrumb.textContent = '';
    var crumbs = parseBreadcrumb(fp.path);
    crumbs.forEach(function (seg, i) {
      if (i > 0) {
        var sep = document.createElement('span');
        sep.className = 'fp-sep';
        sep.setAttribute('aria-hidden', 'true');
        sep.textContent = '/';
        dom.fpBreadcrumb.appendChild(sep);
      }
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'fp-crumb';
      btn.textContent = seg.label;
      if (i === crumbs.length - 1) btn.setAttribute('aria-current', 'location');
      btn.addEventListener('click', function () { loadFolder(seg.path); });
      dom.fpBreadcrumb.appendChild(btn);
    });

    // Drives
    dom.fpDrives.textContent = '';
    var drives = Array.isArray(fp.drives) ? fp.drives : [];
    dom.fpDrives.hidden = drives.length === 0;
    if (drives.length) {
      var dLabel = document.createElement('span');
      dLabel.className = 'fp-section-label';
      dLabel.textContent = 'Drives:';
      dom.fpDrives.appendChild(dLabel);
      drives.forEach(function (d) {
        var dName = typeof d === 'string' ? d : (d && (d.name || d.path) ? String(d.name || d.path) : '');
        var dPath = typeof d === 'string' ? d : (d && (d.path || d.name) ? String(d.path || d.name) : '');
        if (!dPath) return;
        var pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'fp-pill';
        pill.textContent = dName;
        pill.addEventListener('click', function () { loadFolder(dPath); });
        dom.fpDrives.appendChild(pill);
      });
    }

    // Recent folders
    dom.fpRecent.textContent = '';
    var recents = getRecentFolders();
    dom.fpRecent.hidden = recents.length === 0;
    if (recents.length) {
      var rLabel = document.createElement('span');
      rLabel.className = 'fp-section-label';
      rLabel.textContent = 'Recent:';
      dom.fpRecent.appendChild(rLabel);
      recents.forEach(function (rPath) {
        var pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'fp-pill';
        pill.textContent = rPath;
        pill.title = rPath;
        pill.addEventListener('click', function () { loadFolder(rPath); });
        dom.fpRecent.appendChild(pill);
      });
    }

    // Status
    if (fp.loading) {
      dom.fpStatus.hidden = false;
      dom.fpStatus.removeAttribute('data-tone');
      dom.fpStatus.textContent = 'Loading folders…';
    } else if (fp.error) {
      dom.fpStatus.hidden = false;
      dom.fpStatus.setAttribute('data-tone', 'error');
      dom.fpStatus.textContent = fp.error;
    } else {
      dom.fpStatus.hidden = true;
      dom.fpStatus.textContent = '';
    }

    // Subfolder list
    dom.fpList.textContent = '';
    dom.fpList.setAttribute('aria-busy', fp.loading ? 'true' : 'false');
    var dirs = Array.isArray(fp.dirs) ? fp.dirs : [];
    if (!fp.loading && !fp.error && dirs.length === 0) {
      var empty = document.createElement('div');
      empty.className = 'fp-empty';
      empty.textContent = 'No subfolders here.';
      dom.fpList.appendChild(empty);
      return;
    }
    var frag = document.createDocumentFragment();
    dirs.forEach(function (dir) {
      if (!dir || typeof dir !== 'object') return;
      var dirName = dir.name != null ? String(dir.name) : String(dir.path || '');
      var dirPath = dir.path != null ? String(dir.path) : dirName;
      var item = document.createElement('div');
      item.setAttribute('role', 'listitem');
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'fp-dir-btn';
      btn.appendChild(createSvgIcon('folder'));
      var nm = document.createElement('span');
      nm.className = 'fp-dir-name';
      nm.textContent = dirName;
      nm.title = dirPath;
      btn.appendChild(nm);
      btn.addEventListener('click', function () { loadFolder(dirPath); });
      item.appendChild(btn);
      frag.appendChild(item);
    });
    dom.fpList.appendChild(frag);
  }

  async function loadFolder(pathStr) {
    var fp = state.folderPicker;
    var reqId = ++fp.reqId;
    fp.loading = true;
    fp.error = '';
    renderFolderPicker();
    try {
      var query = pathStr && pathStr !== '.' ? '?path=' + encodeURIComponent(pathStr) : '?path=';
      var data = await apiFetch('/api/fs' + query);
      if (reqId !== fp.reqId) return;
      fp.path = data && data.path != null ? String(data.path) : (pathStr || '.');
      fp.parent = data && data.parent != null ? String(data.parent) : null;
      fp.dirs = data && Array.isArray(data.dirs) ? data.dirs : [];
      fp.drives = data && Array.isArray(data.drives) ? data.drives : [];
      fp.error = '';
    } catch (err) {
      if (reqId !== fp.reqId) return;
      if (!(err instanceof AuthError)) {
        fp.error = 'Could not browse folder: ' + err.message;
      }
    } finally {
      if (reqId === fp.reqId) {
        fp.loading = false;
        renderFolderPicker();
      }
    }
  }

  function openFolderPicker() {
    state.folderPicker.open = true;
    renderFolderPicker();
    var initial = dom.fieldCwd.value.trim();
    if ((!initial || initial === '.') && state.workspace && state.workspace.path) initial = state.workspace.path;
    loadFolder(initial);
  }

  function closeFolderPicker() {
    state.folderPicker.open = false;
    state.folderPicker.reqId += 1;
    state.folderPicker.loading = false;
    renderFolderPicker();
  }

  // ------------------------------------------------------------------------
  // Skills View (GET /api/skills?cwd=)
  // ------------------------------------------------------------------------
  var SKILLS_ORDER = [['claude', 'Claude'], ['codex', 'Codex'], ['agy', 'Gemini']];

  function dashValue(val) {
    return val == null || val === '' ? '-' : String(val);
  }

  async function loadSkills(cwdOverride) {
    if (state.unauthorized) return;
    var rev = ++state.skillsRevision;
    var cwd = cwdOverride != null ? String(cwdOverride).trim() : (dom.skillsCwd.value.trim() || '.');
    if (!cwd) cwd = '.';
    state.skillsLoading = true;
    dom.skillsRefresh.disabled = true;
    dom.skillsRefresh.textContent = 'Refreshing…';
    dom.skillsView.setAttribute('aria-busy', 'true');
    if (!state.skills) {
      dom.skillsNotice.hidden = false;
      dom.skillsNotice.textContent = 'Loading skills…';
    }
    try {
      var data = await apiFetch('/api/skills?cwd=' + encodeURIComponent(cwd));
      if (rev !== state.skillsRevision) return;
      state.skills = data && Array.isArray(data.providers) ? data.providers : [];
      dom.skillsNotice.hidden = true;
      renderSkills();
    } catch (err) {
      if (rev !== state.skillsRevision) return;
      if (!(err instanceof AuthError)) {
        dom.skillsNotice.hidden = false;
        dom.skillsNotice.textContent = (state.skills ? 'Showing earlier data. ' : 'Could not load skills. ') + err.message;
      }
    } finally {
      if (rev === state.skillsRevision) {
        state.skillsLoading = false;
        dom.skillsRefresh.disabled = false;
        dom.skillsRefresh.textContent = 'Refresh';
        dom.skillsView.setAttribute('aria-busy', 'false');
      }
    }
  }

  function renderSkills() {
    var rawList = Array.isArray(state.skills) ? state.skills.slice() : [];
    var groups = SKILLS_ORDER.map(function (pair) {
      var idx = rawList.findIndex(function (p) { return p && p.backend === pair[0]; });
      return { backend: pair[0], label: pair[1], entry: idx >= 0 ? rawList.splice(idx, 1)[0] : null };
    });
    rawList.forEach(function (p) {
      if (p && p.backend) groups.push({ backend: String(p.backend), label: String(p.backend), entry: p });
    });

    var q = state.skillsQuery.trim().toLowerCase();
    var totalSkills = 0;
    var totalPlugins = 0;
    var matchedSkills = 0;
    var matchedPlugins = 0;

    dom.skillsGroups.textContent = '';
    var frag = document.createDocumentFragment();

    groups.forEach(function (group) {
      var entry = group.entry || {};
      var allSkills = Array.isArray(entry.skills) ? entry.skills : [];
      var allPlugins = Array.isArray(entry.plugins) ? entry.plugins : [];
      totalSkills += allSkills.length;
      totalPlugins += allPlugins.length;

      var providerMatches = q && (group.label.toLowerCase().indexOf(q) !== -1 || group.backend.toLowerCase().indexOf(q) !== -1);
      var skills = !q || providerMatches ? allSkills : allSkills.filter(function (s) {
        return [s && s.name, s && s.description, s && s.source].join(' ').toLowerCase().indexOf(q) !== -1;
      });
      var plugins = !q || providerMatches ? allPlugins : allPlugins.filter(function (p) {
        return [p && p.name, p && p.description, p && p.version].join(' ').toLowerCase().indexOf(q) !== -1;
      });

      matchedSkills += skills.length;
      matchedPlugins += plugins.length;

      var section = document.createElement('section');
      section.className = 'skills-group';
      section.setAttribute('aria-label', group.label);

      var head = document.createElement('div');
      head.className = 'skills-group-head';
      var title = document.createElement('h2');
      title.className = 'skills-group-title';
      title.textContent = group.label;
      head.appendChild(title);

      var count = document.createElement('span');
      count.className = 'skills-group-count';
      var sCount = q ? skills.length + '/' + allSkills.length : String(allSkills.length);
      var pCount = q ? plugins.length + '/' + allPlugins.length : String(allPlugins.length);
      count.textContent = sCount + (allSkills.length === 1 ? ' skill · ' : ' skills · ') + pCount + (allPlugins.length === 1 ? ' plugin' : ' plugins');
      head.appendChild(count);
      section.appendChild(head);

      if (entry.note != null && String(entry.note).trim()) {
        var note = document.createElement('p');
        note.className = 'skills-note';
        note.textContent = String(entry.note);
        section.appendChild(note);
      }

      if (skills.length === 0 && plugins.length === 0) {
        var empty = document.createElement('p');
        empty.className = 'skills-empty';
        empty.textContent = q && (allSkills.length > 0 || allPlugins.length > 0)
          ? 'No skills or plugins match "' + state.skillsQuery.trim() + '".'
          : 'No skills or plugins reported for ' + group.label + '.';
        section.appendChild(empty);
      } else {
        if (skills.length > 0) {
          var sh = document.createElement('h3');
          sh.className = 'skills-subhead';
          sh.textContent = 'Skills (' + skills.length + ')';
          section.appendChild(sh);

          var sGrid = document.createElement('div');
          sGrid.className = 'skills-grid';
          skills.forEach(function (sk) {
            var card = document.createElement('article');
            card.className = 'skill-card';
            var ch = document.createElement('div');
            ch.className = 'skill-card-head';
            var nm = document.createElement('span');
            nm.className = 'skill-name';
            nm.textContent = dashValue(sk && sk.name);
            ch.appendChild(nm);
            card.appendChild(ch);

            var desc = document.createElement('p');
            desc.className = 'skill-desc';
            desc.textContent = dashValue(sk && sk.description);
            card.appendChild(desc);

            var meta = document.createElement('div');
            meta.className = 'skill-meta';
            var src = document.createElement('span');
            src.textContent = 'Source: ' + dashValue(sk && sk.source);
            meta.appendChild(src);
            card.appendChild(meta);
            sGrid.appendChild(card);
          });
          section.appendChild(sGrid);
        }

        if (plugins.length > 0) {
          var ph = document.createElement('h3');
          ph.className = 'skills-subhead';
          ph.textContent = 'Plugins (' + plugins.length + ')';
          section.appendChild(ph);

          var pGrid = document.createElement('div');
          pGrid.className = 'skills-grid';
          plugins.forEach(function (pl) {
            var card = document.createElement('article');
            card.className = 'skill-card';
            var ch = document.createElement('div');
            ch.className = 'skill-card-head';
            var nm = document.createElement('span');
            nm.className = 'skill-name';
            nm.textContent = dashValue(pl && pl.name);
            ch.appendChild(nm);

            var badge = document.createElement('span');
            badge.className = 'skill-badge';
            if (pl && pl.enabled === true) {
              badge.setAttribute('data-state', 'enabled');
              badge.textContent = 'Enabled';
            } else if (pl && pl.enabled === false) {
              badge.setAttribute('data-state', 'disabled');
              badge.textContent = 'Disabled';
            } else {
              badge.textContent = '-';
            }
            ch.appendChild(badge);
            card.appendChild(ch);

            var desc = document.createElement('p');
            desc.className = 'skill-desc';
            desc.textContent = dashValue(pl && pl.description);
            card.appendChild(desc);

            var meta = document.createElement('div');
            meta.className = 'skill-meta';
            var ver = document.createElement('span');
            ver.textContent = 'Version: ' + dashValue(pl && pl.version);
            meta.appendChild(ver);
            card.appendChild(meta);
            pGrid.appendChild(card);
          });
          section.appendChild(pGrid);
        }
      }

      frag.appendChild(section);
    });

    dom.skillsGroups.appendChild(frag);

    dom.skillsSummary.textContent = '';
    var sumText = document.createElement('span');
    sumText.textContent = q
      ? 'Showing ' + matchedSkills + ' of ' + totalSkills + ' skills and ' + matchedPlugins + ' of ' + totalPlugins + ' plugins'
      : totalSkills + (totalSkills === 1 ? ' skill · ' : ' skills · ') + totalPlugins + (totalPlugins === 1 ? ' plugin across ' : ' plugins across ') + groups.length + ' providers';
    dom.skillsSummary.appendChild(sumText);
    if (q) {
      var clearBtn = document.createElement('button');
      clearBtn.type = 'button';
      clearBtn.className = 'text-btn';
      clearBtn.textContent = 'Clear search';
      clearBtn.addEventListener('click', function () {
        state.skillsQuery = '';
        dom.skillsSearch.value = '';
        renderSkills();
        dom.skillsSearch.focus();
      });
      dom.skillsSummary.appendChild(clearBtn);
    }
  }

  // ------------------------------------------------------------------------
  // Workspace Header, Workspace Switcher & Live Changes Panel with Diffs
  // ------------------------------------------------------------------------
  function acceptWorkspace(ws) {
    if (!ws || typeof ws !== 'object') return;
    var prevPath = state.workspace && state.workspace.path;
    state.workspace = ws;
    if (ws.path) saveRecentFolder(ws.path);
    renderWorkspaceHeader();
    if (prevPath && prevPath !== ws.path) {
      state.changes = null;
      state.changesError = '';
      state.selectedDiffPath = null;
      state.diffData = null;
      state.diffError = '';
      updateChangesBadge();
      if (state.changesOpen) loadChanges();
      state.skills = null;
      if (!state.skillsCwdTouched && ws.path) dom.skillsCwd.value = ws.path;
      if (state.view === 'skills') loadSkills();
    }
  }

  function renderWorkspaceHeader() {
    var ws = state.workspace;
    if (!ws || !ws.path) {
      dom.workspaceBar.hidden = true;
      return;
    }
    dom.workspaceBar.hidden = false;
    dom.workspaceName.textContent = ws.name || ws.path;
    dom.workspaceName.title = ws.path;
    if (ws.branch) {
      dom.workspaceBranch.hidden = false;
      dom.workspaceBranch.textContent = ws.branch;
      dom.workspaceBranch.title = 'Git branch: ' + ws.branch;
    } else {
      dom.workspaceBranch.hidden = true;
      dom.workspaceBranch.textContent = '';
    }
    updateChangesBadge();
  }

  async function loadWorkspace() {
    try {
      var res = await fetch('/api/workspace', { credentials: 'same-origin' });
      if (res.status === 401) { showUnauthorized(); return; }
      if (!res.ok) { dom.workspaceBar.hidden = true; return; }
      acceptWorkspace(await res.json());
    } catch (_) {
      dom.workspaceBar.hidden = true;
    }
  }

  function renderWsPicker() {
    var fp = state.wsPicker;
    dom.wsFpUpBtn.disabled = fp.loading || !fp.parent || fp.parent === fp.path;
    dom.wsFpUseBtn.disabled = fp.loading || !fp.path || state.workspaceSwitching;
    dom.wsFpCurrent.textContent = fp.path || '';
    dom.wsFpCurrent.title = fp.path || '';

    dom.wsFpBreadcrumb.textContent = '';
    var crumbs = parseBreadcrumb(fp.path);
    crumbs.forEach(function (seg, i) {
      if (i > 0) {
        var sep = document.createElement('span');
        sep.className = 'fp-sep';
        sep.setAttribute('aria-hidden', 'true');
        sep.textContent = '/';
        dom.wsFpBreadcrumb.appendChild(sep);
      }
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'fp-crumb';
      btn.textContent = seg.label;
      if (i === crumbs.length - 1) btn.setAttribute('aria-current', 'location');
      btn.addEventListener('click', function () { loadWsFolder(seg.path); });
      dom.wsFpBreadcrumb.appendChild(btn);
    });

    dom.wsFpDrives.textContent = '';
    var drives = Array.isArray(fp.drives) ? fp.drives : [];
    dom.wsFpDrives.hidden = drives.length === 0;
    if (drives.length) {
      var dLabel = document.createElement('span');
      dLabel.className = 'fp-section-label';
      dLabel.textContent = 'Drives:';
      dom.wsFpDrives.appendChild(dLabel);
      drives.forEach(function (d) {
        var dPath = typeof d === 'string' ? d : (d && (d.path || d.name) ? String(d.path || d.name) : '');
        if (!dPath) return;
        var pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'fp-pill';
        pill.textContent = dPath;
        pill.addEventListener('click', function () { loadWsFolder(dPath); });
        dom.wsFpDrives.appendChild(pill);
      });
    }

    dom.wsFpRecent.textContent = '';
    var recents = getRecentFolders();
    dom.wsFpRecent.hidden = recents.length === 0;
    if (recents.length) {
      var rLabel = document.createElement('span');
      rLabel.className = 'fp-section-label';
      rLabel.textContent = 'Recent:';
      dom.wsFpRecent.appendChild(rLabel);
      recents.forEach(function (rPath) {
        var pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'fp-pill';
        pill.textContent = rPath;
        pill.title = rPath;
        pill.addEventListener('click', function () {
          dom.wsPathInput.value = rPath;
          loadWsFolder(rPath);
        });
        dom.wsFpRecent.appendChild(pill);
      });
    }

    if (fp.loading) {
      dom.wsFpStatus.hidden = false;
      dom.wsFpStatus.removeAttribute('data-tone');
      dom.wsFpStatus.textContent = 'Loading folders…';
    } else if (fp.error) {
      dom.wsFpStatus.hidden = false;
      dom.wsFpStatus.setAttribute('data-tone', 'error');
      dom.wsFpStatus.textContent = fp.error;
    } else {
      dom.wsFpStatus.hidden = true;
      dom.wsFpStatus.textContent = '';
    }

    dom.wsFpList.textContent = '';
    dom.wsFpList.setAttribute('aria-busy', fp.loading ? 'true' : 'false');
    var dirs = Array.isArray(fp.dirs) ? fp.dirs : [];
    if (!fp.loading && !fp.error && dirs.length === 0) {
      var empty = document.createElement('div');
      empty.className = 'fp-empty';
      empty.textContent = 'No subfolders here.';
      dom.wsFpList.appendChild(empty);
      return;
    }
    var frag = document.createDocumentFragment();
    dirs.forEach(function (dir) {
      if (!dir || typeof dir !== 'object') return;
      var dirName = dir.name != null ? String(dir.name) : String(dir.path || '');
      var dirPath = dir.path != null ? String(dir.path) : dirName;
      var item = document.createElement('div');
      item.setAttribute('role', 'listitem');
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'fp-dir-btn';
      btn.appendChild(createSvgIcon('folder'));
      var nm = document.createElement('span');
      nm.className = 'fp-dir-name';
      nm.textContent = dirName;
      nm.title = dirPath;
      btn.appendChild(nm);
      btn.addEventListener('click', function () { loadWsFolder(dirPath); });
      item.appendChild(btn);
      frag.appendChild(item);
    });
    dom.wsFpList.appendChild(frag);
  }

  async function loadWsFolder(pathStr) {
    var fp = state.wsPicker;
    var reqId = ++fp.reqId;
    fp.loading = true;
    fp.error = '';
    renderWsPicker();
    try {
      var query = pathStr && pathStr !== '.' ? '?path=' + encodeURIComponent(pathStr) : '?path=';
      var data = await apiFetch('/api/fs' + query);
      if (reqId !== fp.reqId) return;
      fp.path = data && data.path != null ? String(data.path) : (pathStr || '.');
      fp.parent = data && data.parent != null ? String(data.parent) : null;
      fp.dirs = data && Array.isArray(data.dirs) ? data.dirs : [];
      fp.drives = data && Array.isArray(data.drives) ? data.drives : [];
      dom.wsPathInput.value = fp.path;
      fp.error = '';
    } catch (err) {
      if (reqId !== fp.reqId) return;
      if (!(err instanceof AuthError)) fp.error = 'Could not browse folder: ' + err.message;
    } finally {
      if (reqId === fp.reqId) {
        fp.loading = false;
        renderWsPicker();
      }
    }
  }

  function openWorkspaceModal() {
    if (currentModal()) return;
    dom.wsSwitchError.hidden = true;
    dom.wsSwitchError.textContent = '';
    var initial = (state.workspace && state.workspace.path) || '';
    dom.wsPathInput.value = initial;
    openModal(dom.workspaceModal, dom.wsPathInput);
    loadWsFolder(initial);
  }

  async function switchWorkspace(targetPath) {
    var clean = String(targetPath || '').trim();
    if (!clean || state.workspaceSwitching) return;
    state.workspaceSwitching = true;
    dom.wsSwitchSubmit.disabled = true;
    dom.wsFpUseBtn.disabled = true;
    dom.wsSwitchError.hidden = true;
    try {
      var ws = await apiFetch('/api/workspace', { method: 'POST', body: { path: clean } });
      acceptWorkspace(ws);
      closeModal(dom.workspaceModal);
      showToast('Switched workspace to ' + (ws && ws.name ? ws.name : clean));
    } catch (err) {
      if (!(err instanceof AuthError)) {
        dom.wsSwitchError.textContent = 'Could not switch workspace: ' + err.message;
        dom.wsSwitchError.hidden = false;
        dom.wsSwitchError.focus();
      }
    } finally {
      state.workspaceSwitching = false;
      dom.wsSwitchSubmit.disabled = false;
      dom.wsFpUseBtn.disabled = state.wsPicker.loading || !state.wsPicker.path;
    }
  }

  function updateChangesBadge() {
    var files = state.changes && Array.isArray(state.changes.files) ? state.changes.files : null;
    if (files && files.length > 0) {
      dom.changesCount.hidden = false;
      dom.changesCount.textContent = files.length > 99 ? '99+' : String(files.length);
    } else {
      dom.changesCount.hidden = true;
      dom.changesCount.textContent = '0';
    }
  }

  function acceptChanges(data) {
    if (!data || typeof data !== 'object') return;
    state.changes = data;
    state.changesError = '';
    updateChangesBadge();
    if (state.changesOpen) {
      renderChangesPanel();
      if (state.selectedDiffPath) {
        var stillPresent = Array.isArray(data.files) && data.files.some(function (f) { return f && f.path === state.selectedDiffPath; });
        if (stillPresent) loadDiff(state.selectedDiffPath, true);
        else {
          state.selectedDiffPath = null;
          state.diffData = null;
          renderDiffPane();
        }
      }
    }
  }

  function setChangesOpen(open) {
    state.changesOpen = Boolean(open);
    dom.changesPanel.hidden = !state.changesOpen;
    dom.changesToggleBtn.setAttribute('aria-expanded', state.changesOpen ? 'true' : 'false');
    if (state.changesOpen) {
      if (!state.changes) loadChanges();
      else renderChangesPanel();
    }
  }

  async function loadChanges() {
    if (state.unauthorized) return;
    var rev = ++state.changesRevision;
    state.changesLoading = true;
    state.changesError = '';
    dom.changesRefreshBtn.disabled = true;
    dom.changesRefreshBtn.textContent = 'Refreshing…';
    if (state.changesOpen) renderChangesPanel();
    try {
      var data = await apiFetch('/api/workspace/changes');
      if (rev !== state.changesRevision) return;
      acceptChanges(data);
    } catch (err) {
      if (rev !== state.changesRevision) return;
      if (!(err instanceof AuthError)) {
        state.changesError = 'Could not load changes: ' + err.message;
        if (state.changesOpen) renderChangesPanel();
      }
    } finally {
      if (rev === state.changesRevision) {
        state.changesLoading = false;
        dom.changesRefreshBtn.disabled = false;
        dom.changesRefreshBtn.textContent = 'Refresh';
        if (state.changesOpen) renderChangesPanel();
      }
    }
  }

  function renderChangesPanel() {
    var data = state.changes;
    if (state.changesError) {
      dom.changesNotice.hidden = false;
      dom.changesNotice.setAttribute('data-tone', 'error');
      dom.changesNotice.textContent = state.changesError;
    } else if (state.changesLoading && !data) {
      dom.changesNotice.hidden = false;
      dom.changesNotice.removeAttribute('data-tone');
      dom.changesNotice.textContent = 'Loading changes…';
    } else if (data && (data.note || data.truncated)) {
      dom.changesNotice.hidden = false;
      dom.changesNotice.removeAttribute('data-tone');
      var parts = [];
      if (data.note) parts.push(String(data.note));
      if (data.truncated) parts.push('List truncated.');
      dom.changesNotice.textContent = parts.join(' ');
    } else {
      dom.changesNotice.hidden = true;
      dom.changesNotice.textContent = '';
    }

    dom.changesList.textContent = '';
    var files = data && Array.isArray(data.files) ? data.files : [];
    if (!state.changesLoading && data && files.length === 0) {
      var empty = document.createElement('div');
      empty.className = 'changes-empty';
      empty.textContent = data.git === false ? 'No Git repository detected.' : 'Working tree is clean.';
      dom.changesList.appendChild(empty);
      renderDiffPane();
      return;
    }

    var frag = document.createDocumentFragment();
    files.forEach(function (f) {
      if (!f || !f.path) return;
      var item = document.createElement('div');
      item.setAttribute('role', 'listitem');
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'changes-item' + (state.selectedDiffPath === f.path ? ' is-selected' : '');
      if (state.selectedDiffPath === f.path) btn.setAttribute('aria-current', 'true');

      var code = String(f.status || '?').trim() || '?';
      var st = document.createElement('span');
      st.className = 'changes-status';
      st.setAttribute('data-code', code.charAt(0) === '?' ? '??' : code.charAt(0));
      st.textContent = code;
      btn.appendChild(st);

      var pEl = document.createElement('span');
      pEl.className = 'changes-path';
      pEl.textContent = f.path;
      pEl.title = f.path;
      btn.appendChild(pEl);

      var statsEl = document.createElement('span');
      statsEl.className = 'changes-stats';
      if (f.added != null || f.removed != null) {
        if (f.added != null) {
          var a = document.createElement('span');
          a.className = 'stat-add';
          a.textContent = '+' + f.added;
          statsEl.appendChild(a);
        }
        if (f.removed != null) {
          var r = document.createElement('span');
          r.className = 'stat-del';
          r.textContent = '-' + f.removed;
          statsEl.appendChild(r);
        }
      } else {
        statsEl.textContent = '-';
      }
      btn.appendChild(statsEl);

      btn.addEventListener('click', function () { loadDiff(f.path, false); });
      item.appendChild(btn);
      frag.appendChild(item);
    });
    dom.changesList.appendChild(frag);
    renderDiffPane();
  }

  async function loadDiff(filePath, silent) {
    if (!filePath || state.unauthorized) return;
    var reqId = ++state.diffReqId;
    state.selectedDiffPath = filePath;
    if (!silent) {
      state.diffLoading = true;
      state.diffError = '';
      state.diffData = null;
      renderChangesPanel();
    }
    try {
      var data = await apiFetch('/api/workspace/diff?path=' + encodeURIComponent(filePath));
      if (reqId !== state.diffReqId) return;
      state.diffData = data;
      state.diffError = '';
    } catch (err) {
      if (reqId !== state.diffReqId) return;
      if (!(err instanceof AuthError)) state.diffError = err.message || 'Could not load diff.';
    } finally {
      if (reqId === state.diffReqId) {
        state.diffLoading = false;
        renderDiffPane();
      }
    }
  }

  function renderDiffPane() {
    if (!state.selectedDiffPath) {
      dom.changesDiffPane.hidden = true;
      return;
    }
    dom.changesDiffPane.hidden = false;
    dom.diffPath.textContent = state.selectedDiffPath;
    dom.diffPath.title = state.selectedDiffPath;
    dom.diffTrunc.hidden = !(state.diffData && state.diffData.truncated);
    dom.changesDiffBody.textContent = '';

    if (state.diffLoading) {
      var ld = document.createElement('div');
      ld.className = 'diff-empty';
      ld.textContent = 'Loading diff…';
      dom.changesDiffBody.appendChild(ld);
      return;
    }
    if (state.diffError) {
      var er = document.createElement('div');
      er.className = 'diff-empty';
      er.textContent = state.diffError;
      dom.changesDiffBody.appendChild(er);
      return;
    }
    var raw = state.diffData && typeof state.diffData.diff === 'string' ? state.diffData.diff : '';
    if (!raw.trim()) {
      var em = document.createElement('div');
      em.className = 'diff-empty';
      em.textContent = 'No diff available for this file.';
      dom.changesDiffBody.appendChild(em);
      return;
    }
    var frag = document.createDocumentFragment();
    raw.split(/\r?\n/).forEach(function (line) {
      var row = document.createElement('div');
      row.className = 'diff-line';
      if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('diff ') || line.startsWith('index ')) {
        row.classList.add('diff-meta');
      } else if (line.startsWith('@@')) {
        row.classList.add('diff-hunk');
      } else if (line.startsWith('+')) {
        row.classList.add('diff-add');
      } else if (line.startsWith('-')) {
        row.classList.add('diff-del');
      }
      row.textContent = line;
      frag.appendChild(row);
    });
    dom.changesDiffBody.appendChild(frag);
  }

  function setFieldError(key, message) {
    var input = document.getElementById('field-' + key);
    var error = document.getElementById(key + '-error');
    input.setAttribute('aria-invalid', message ? 'true' : 'false');
    error.textContent = message;
    error.hidden = !message;
  }

  function validateField(key) {
    var message = '';
    var value = document.getElementById('field-' + key).value.trim();
    if (key === 'name') {
      if (!value) message = 'Enter a name for this agent.';
      else if (!/^[\p{L}\p{N}_.-]{1,24}$/u.test(value)) message = 'Use 1–24 letters, numbers, dashes, underscores or dots.';
      else if (Array.from(state.agents.keys()).some(function (name) { return name.toLowerCase() === value.toLowerCase(); }) || (state.manager.available && value.toLowerCase() === String(state.manager.name).toLowerCase())) message = 'That name is already in use. Choose a different name to keep the existing agent.';
    } else if (key === 'backend') {
      if (!state.metaLoaded || !value) message = 'Choose an available AI provider. If none appear, close this dialog and try again.';
    } else if (key === 'cwd' && /[\x00-\x1f]/.test(value)) message = 'Enter a folder path without line breaks or control characters.';
    setFieldError(key, message);
    return !message;
  }

  function showFormErrors() {
    var errors = ['name', 'backend', 'cwd'].filter(function (key) { return !document.getElementById(key + '-error').hidden; });
    dom.newAgentError.textContent = errors.length ? 'Check these fields before creating your agent: ' : '';
    errors.forEach(function (key, index) {
      if (index) dom.newAgentError.appendChild(document.createTextNode(' · '));
      var link = document.createElement('a');
      link.href = '#field-' + key;
      link.textContent = { name: 'Name', backend: 'AI provider', cwd: 'Project folder' }[key];
      link.addEventListener('click', function (e) { e.preventDefault(); document.getElementById('field-' + key).focus(); });
      dom.newAgentError.appendChild(link);
    });
    dom.newAgentError.hidden = !errors.length;
    if (errors.length) dom.newAgentError.focus();
  }

  function currentModal() {
    return [dom.authOverlay, dom.newAgentModal, dom.confirmRemoveModal, dom.commandModal, dom.shortcutsModal, dom.quotaModal, dom.workspaceModal].find(function (el) { return !el.hidden; }) || null;
  }

  function updateActionBar() {
    document.querySelectorAll('#fkeys [data-click]').forEach(function (button) {
      var target = document.getElementById(button.getAttribute('data-click'));
      button.disabled = !target || target.disabled || target.hidden || (target === dom.managerOpenBtn && !state.manager.available) || ((target === dom.stopAgentBtn || target === dom.removeAgentBtn || target === dom.jumpLatestBtn) && !state.selected);
    });
  }

  function focusAgentSearch() {
    if (mobileLayout.matches) { showTab('agents'); dom.agentFilter.focus(); }
    else {
      document.getElementById('app-shell').classList.remove('sidebar-collapsed');
      syncToggleState();
      dom.agentFilter.focus();
    }
  }

  var commandItems = [];
  var commandIndex = 0;
  function availableCommands() {
    var commands = [
      { label: 'Open Usage and statistics', run: function () { setView('usage', true); } },
      { label: 'Open Skills and plugins', run: function () { setView('skills', true); } },
      { label: 'Open agent conversations', run: function () { setView('agents'); } },
      { label: (state.changesOpen ? 'Hide' : 'Show') + ' workspace changes', run: function () { setChangesOpen(!state.changesOpen); } },
      { label: 'Switch workspace…', run: openWorkspaceModal },
      { label: 'Create a new agent', hint: 'F2', run: openNewAgentModal },
      { label: 'Search agents', hint: 'F3', run: focusAgentSearch },
      { label: 'Switch to ' + (getCurrentTheme() === 'dark' ? 'light' : 'dark') + ' theme', run: function () { dom.themeToggle.click(); } },
      { label: (dom.officePanel.open ? 'Hide' : 'Show') + ' agent office', run: function () { dom.officePanel.open = !dom.officePanel.open; } },
      { label: state.showStopped ? 'Hide stopped agents' : 'Show stopped agents', hint: 'F4', run: function () { dom.showStopped.click(); } },
      { label: 'Keyboard shortcuts', hint: 'F1', run: openShortcuts }
    ];
    if (state.selected) {
      commands.push({ label: 'Jump to latest message', hint: 'F7', run: function () { scrollFeedToBottom(); dom.chatFeed.focus(); } });
      if (state.selected !== MANAGER_KEY) {
        if (!dom.stopAgentBtn.disabled) commands.push({ label: 'Stop agent ' + state.selected, hint: 'F8', run: handleStopAgent });
        commands.push({ label: 'Remove agent ' + state.selected + '…', hint: 'Confirmation', run: handleRequestRemoveAgent });
      }
    }
    if (state.manager.available) commands.push({ label: 'Open Manager conversation', hint: 'F5', run: handleManagerOpen });
    Array.from(state.agents.values()).filter(function (agent) { return state.showStopped || normalizeStatus(agent.status) !== 'stopped'; }).forEach(function (agent) {
      commands.push({ label: 'Open ' + agent.name, hint: statusLabel(agent.status), run: function () { selectAgent(agent.name); } });
    });
    return commands;
  }

  function markCommand(index) {
    commandIndex = index;
    var options = dom.commandResults.querySelectorAll('.command-option');
    options.forEach(function (option, i) { option.setAttribute('aria-selected', i === index ? 'true' : 'false'); });
    if (options[index]) {
      dom.commandInput.setAttribute('aria-activedescendant', options[index].id);
      options[index].scrollIntoView({ block: 'nearest' });
    } else dom.commandInput.removeAttribute('aria-activedescendant');
  }

  function renderCommands() {
    var q = dom.commandInput.value.trim().toLowerCase();
    commandItems = availableCommands().filter(function (item) { return (item.label + ' ' + (item.hint || '')).toLowerCase().includes(q); });
    dom.commandResults.textContent = '';
    commandItems.forEach(function (item, i) {
      var option = document.createElement('button');
      option.type = 'button';
      option.className = 'command-option';
      option.id = 'command-option-' + i;
      option.setAttribute('role', 'option');
      option.tabIndex = -1;
      var label = document.createElement('span');
      label.textContent = item.label;
      option.appendChild(label);
      if (item.hint) option.appendChild(procCell('', item.hint));
      option.addEventListener('click', function () { runCommand(i); });
      dom.commandResults.appendChild(option);
    });
    if (!commandItems.length) {
      var empty = procCell('field-hint', 'No matching commands or agents. Try a shorter search.');
      empty.setAttribute('role', 'status');
      dom.commandResults.appendChild(empty);
    }
    markCommand(0);
  }

  function runCommand(index) {
    var item = commandItems[index];
    if (!item) return;
    closeModal(dom.commandModal);
    item.run();
  }

  function openCommands() {
    if (currentModal()) return;
    dom.commandInput.value = '';
    openModal(dom.commandModal, dom.commandInput);
    renderCommands();
  }

  function openShortcuts() {
    if (!currentModal()) openModal(dom.shortcutsModal, dom.shortcutsModal.querySelector('button'));
  }

  // ------------------------------------------------------------------------
  // User Actions
  // ------------------------------------------------------------------------
  async function handleCreateAgent(e) {
    e.preventDefault();
    if (state.creating || !state.metaLoaded) return;
    if (hasUploadingAttachments('modal')) {
      showToast('Wait for attachments to finish uploading.', 'error');
      return;
    }
    var name = dom.fieldName.value.trim();
    var valid = ['name', 'backend', 'cwd'].map(validateField).every(Boolean);
    if (!valid) {
      showFormErrors();
      return;
    }

    dom.newAgentError.hidden = true;
    state.creating = true;
    dom.newAgentForm.setAttribute('aria-busy', 'true');
    dom.createAgentSubmit.disabled = true;
    dom.createAgentSubmit.textContent = 'Creating…';

    var payload = {
      name: name,
      backend: dom.fieldBackend.value,
      model: dom.fieldModel.value,
      mode: dom.fieldMode.value,
      cwd: dom.fieldCwd.value.trim() || '.',
      task: dom.fieldTask.value.trim()
    };
    var modalAttachmentIds = getReadyAttachmentIds('modal');
    if (modalAttachmentIds.length) payload.attachments = modalAttachmentIds;

    try {
      var res = await apiFetch('/api/agents', { method: 'POST', body: payload });
      var created = (res && res.agent) || (res && res.name ? res : null);
      saveRecentFolder(payload.cwd);
      clearAttachments('modal', false);
      state.creating = false;
      closeModal(dom.newAgentModal);
      if (created && created.name) {
        state.agents.set(String(created.name), created);
        await selectAgent(String(created.name));
      } else {
        await loadAgents();
        if (state.agents.has(name)) {
          await selectAgent(name);
        }
      }
      showToast('Agent "' + name + '" created');
    } catch (err) {
      if (!(err instanceof AuthError)) {
        if (/cwd|folder|directory/i.test(err.message)) {
          setFieldError('cwd', 'This folder could not be opened. Enter an existing folder on the server computer.');
          showFormErrors();
        } else if (/name/i.test(err.message)) {
          setFieldError('name', 'This name is unavailable. Use a different name with 1–24 letters, numbers, dashes, underscores or dots.');
          showFormErrors();
        } else {
          dom.newAgentError.textContent = 'Could not create the agent. ' + err.message;
          dom.newAgentError.hidden = false;
          dom.newAgentError.focus();
        }
        showToast('Agent was not created. Review the highlighted fields or try again.', 'error');
      }
    } finally {
      state.creating = false;
      dom.newAgentForm.setAttribute('aria-busy', 'false');
      dom.createAgentSubmit.disabled = !state.metaLoaded || hasUploadingAttachments('modal');
      dom.createAgentSubmit.textContent = 'Create agent';
    }
  }

  var deferredFeedRefresh = null;
  async function handleSendMessage(e) {
    e.preventDefault();
    if (!state.selected || dom.composerSendBtn.disabled || state.sending.has(state.selected)) return;
    if (hasUploadingAttachments('composer')) {
      showToast('Wait for attachments to finish uploading.', 'error');
      return;
    }
    var text = dom.composerInput.value.trim();
    var attachmentIds = getReadyAttachmentIds('composer');
    if (!text && !attachmentIds.length) return;

    var target = state.selected;
    state.sending.add(target);
    dom.composerSendBtn.disabled = true;
    var sendLabel = dom.composerSendBtn.querySelector('span');
    sendLabel.textContent = 'Sending…';
    var submittedDraft = dom.composerInput.value;
    var body = { text: text };
    if (attachmentIds.length) body.attachments = attachmentIds;

    try {
      var beforeLen = (state.feeds.get(target) || []).length;
      if (target === MANAGER_KEY) {
        await apiFetch('/api/manager', {
          method: 'POST',
          body: body
        });
      } else {
        var encoded = encodeURIComponent(target);
        await apiFetch('/api/agents/' + encoded + '/send', {
          method: 'POST',
          body: body
        });
      }
      if (state.selected === target && dom.composerInput.value === submittedDraft) {
        dom.composerInput.value = '';
        resizeComposer();
      }
      if (state.selected === target) clearAttachments('composer', false);
      else if (drafts.has(target)) {
        var draft = drafts.get(target);
        if (draft.text === submittedDraft) draft.text = '';
        draft.files = [];
      }
      showToast('Message sent to ' + (target === MANAGER_KEY ? 'Manager' : target) + '.');

      // If WS is closed or doesn't echo promptly, refresh feed cleanly
      var wsOpen = state.ws && state.ws.readyState === WebSocket.OPEN;
      if (!wsOpen) {
        await loadFeed(target).catch(function (err) {
          if (!(err instanceof AuthError)) showToast('Your message was sent, but updates could not be refreshed. ' + err.message, 'error');
        });
      } else {
        window.setTimeout(function () {
          var current = state.feeds.get(target) || [];
          if (current.length === beforeLen && state.selected === target && !state.unauthorized) {
            if (document.hidden) deferredFeedRefresh = target;
            else loadFeed(target).catch(function () {});
          }
        }, 900);
      }
    } catch (err) {
      if (!(err instanceof AuthError)) {
        showToast('Send failed: ' + err.message, 'error');
      }
    } finally {
      state.sending.delete(target);
      sendLabel.textContent = 'Send';
      renderActiveHeader();
      if (state.selected === target && !currentModal() && !dom.composerInput.disabled) dom.composerInput.focus();
    }
  }

  async function handleStopAgent() {
    if (!state.selected || state.selected === MANAGER_KEY || dom.stopAgentBtn.disabled) return;
    var name = state.selected;
    state.stopping.add(name);
    dom.stopAgentBtn.disabled = true;
    try {
      await apiFetch('/api/agents/' + encodeURIComponent(name) + '/stop', { method: 'POST' });
      var a = state.agents.get(name);
      if (a) {
        a.status = 'stopped';
        renderSidebar();
        renderActiveHeader();
      }
      showToast('Stopped "' + name + '"');
    } catch (err) {
      if (!(err instanceof AuthError)) {
        showToast('Stop failed: ' + err.message, 'error');
        renderActiveHeader();
      }
    } finally {
      state.stopping.delete(name);
      renderActiveHeader();
    }
  }

  function handleRequestRemoveAgent() {
    if (!state.selected || state.selected === MANAGER_KEY) return;
    state.pendingRemoveName = state.selected;
    dom.confirmRemoveName.textContent = state.selected;
    openModal(dom.confirmRemoveModal, document.getElementById('cancel-remove-btn'));
  }

  async function handleConfirmRemoveAgent() {
    var name = state.pendingRemoveName;
    if (!name || state.removing) return;
    state.removing = true;
    dom.confirmRemoveBtn.disabled = true;
    dom.confirmRemoveBtn.textContent = 'Removing…';
    try {
      await apiFetch('/api/agents/' + encodeURIComponent(name), { method: 'DELETE' });
      state.removing = false;
      closeModal(dom.confirmRemoveModal);
      removeAgentFromState(name);
      showToast('Removed "' + name + '"');
    } catch (err) {
      if (!(err instanceof AuthError)) {
        showToast('Remove failed: ' + err.message, 'error');
      }
    } finally {
      state.removing = false;
      dom.confirmRemoveBtn.disabled = false;
      dom.confirmRemoveBtn.textContent = 'Remove';
    }
  }

  function handleManagerOpen() {
    selectAgent(MANAGER_KEY);
  }

  // ------------------------------------------------------------------------
  // Responsive shell, composer sizing and code copy
  // ------------------------------------------------------------------------
  var shell = document.getElementById('app-shell');
  var mobileLayout = window.matchMedia('(max-width: 767px)');
  var tabs = Array.from(document.querySelectorAll('.mobile-tabs [role="tab"]'));
  var sceneToggle = document.getElementById('scene-toggle');
  var scenePanel = document.getElementById('scene-panel');
  var sceneMap = scenePanel.querySelector('.scene-map');
  var sceneError = scenePanel.querySelector('.scene-error');
  var sceneController, sceneSignature, sceneActive = false, sceneVersion = 0;
  var desktopScene = false;
  try { desktopScene = localStorage.getItem('crewtop-scene') === 'on'; } catch (_) {}

  // Keep an independent map available even if the scene module cannot load.
  function emergencyMap(nodes) {
    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '-150 -150 300 300');
    nodes.forEach(function (node, i) {
      var angle = (i - 1) * 2 * Math.PI / (nodes.length - 1 || 1);
      var x = i ? 110 * Math.sin(angle) : 0;
      var y = i ? -110 * Math.cos(angle) : 0;
      var link = document.createElementNS(svg.namespaceURI, 'line');
      link.setAttribute('x2', x);
      link.setAttribute('y2', y);
      link.setAttribute('stroke', '#bc865a');
      svg.prepend(link);
      var circle = document.createElementNS(svg.namespaceURI, 'circle');
      circle.setAttribute('cx', x);
      circle.setAttribute('cy', y);
      circle.setAttribute('r', i ? 12 : 24);
      circle.setAttribute('fill', node.color);
      circle.setAttribute('stroke', node.signal);
      circle.setAttribute('stroke-width', 5);
      svg.append(circle);
    });
    sceneMap.replaceChildren(svg);
  }

  function syncScene() {
    var agents = [state.manager].concat(Array.from(state.agents.values()));
    var signature = JSON.stringify(agents.map(function (a) { return [a.name, a.status]; }));
    if (signature === sceneSignature) return;
    sceneSignature = signature;
    var palette = getComputedStyle(scenePanel);
    var rows = document.createDocumentFragment();
    var nodes = agents.map(function (agent, i) {
      var name = i ? agent.name : 'Manager';
      var status = normalizeStatus(agent.status);
      var color = palette.getPropertyValue(agentInk(name).slice(4, -1)).trim();
      var signal = palette.getPropertyValue('--st-' + status + '-dot').trim();
      var row = document.createElement('li');
      var title = document.createElement('strong');
      title.textContent = name;
      title.style.color = color;
      row.style.setProperty('--signal', signal);
      row.append(title, procCell('', statusLabel(status)));
      rows.append(row);
      return {name: name, status: status, color: color, signal: signal};
    });
    scenePanel.querySelector('ul').replaceChildren(rows);
    if (sceneController) sceneController.update(nodes);
    else emergencyMap(nodes);
  }

  async function toggleScene(open, retry) {
    if (!retry && sceneActive === open) return;
    var version = ++sceneVersion;
    sceneActive = open;
    sceneController?.close();
    sceneController = null;
    sceneSignature = null;
    sceneError.hidden = true;
    sceneToggle.setAttribute('aria-pressed', String(open));
    shell.classList.toggle('scene-open', open);
    if (!open) {
      sceneMap.replaceChildren();
      scenePanel.querySelector('ul').replaceChildren();
      return;
    }
    syncScene();
    try {
      var module = await import(retry ? './scene.js?retry=' + version : './scene.js');
      if (version !== sceneVersion) return;
      sceneController = module.openScene(sceneMap);
      sceneSignature = null;
      syncScene();
    } catch (_) {
      if (version === sceneVersion) sceneError.hidden = false;
    }
  }

  function showTab(name) {
    if (mobileLayout.matches && name !== 'feed' && dom.chatFeed.clientHeight) {
      state.followLatest = !getFeedMeta(state.selected).detached && isNearBottom(dom.chatFeed);
    }
    shell.dataset.tab = name;
    toggleScene(mobileLayout.matches ? name === 'scene' : desktopScene);
    tabs.forEach(function (tab) {
      var selected = tab.dataset.tab === name;
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
    });
    setMoreMenu(false);
    syncToggleState();
    if (name === 'feed' && state.followLatest && dom.chatFeed.clientHeight) scrollFeedToBottom();
  }

  function syncToggleState() {
    var open = mobileLayout.matches ? shell.dataset.tab === 'agents' : !shell.classList.contains('sidebar-collapsed');
    dom.sidebarToggle.setAttribute('aria-expanded', String(open));
  }

  function bindShell() {
    sceneToggle.addEventListener('click', function () {
      desktopScene = !desktopScene;
      try { localStorage.setItem('crewtop-scene', desktopScene ? 'on' : 'off'); } catch (_) {}
      toggleScene(desktopScene);
    });
    sceneError.querySelector('button').addEventListener('click', function () { toggleScene(true, true); });
    if (!mobileLayout.matches && desktopScene) toggleScene(true);
    tabs.forEach(function (tab, index) {
      tab.addEventListener('click', function () {
        if (tab.dataset.tab === 'feed' && state.view !== 'agents') setView('agents');
        else showTab(tab.dataset.tab);
      });
      tab.addEventListener('keydown', function (event) {
        var next = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        var target = tabs[(next + tabs.length) % tabs.length];
        target.click();
        target.focus();
      });
    });
    document.querySelector('.skip-link').addEventListener('click', function () { showTab('feed'); });
    mobileLayout.addEventListener('change', function () {
      showTab(state.selected || state.view !== 'agents' ? 'feed' : 'agents');
    });
    dom.sidebarToggle.addEventListener('click', function () {
      shell.classList.toggle('sidebar-collapsed');
      syncToggleState();
    });
    syncToggleState();

    // The visual viewport shrinks independently of the layout viewport on iOS.
    var viewport = window.visualViewport;
    function fitViewport() {
      if (viewport.scale !== 1) return;
      shell.classList.toggle('short-viewport', viewport.height <= 520);
      shell.style.setProperty('--viewport-height', viewport.height + 'px');
      shell.style.setProperty('--viewport-top', viewport.offsetTop + 'px');
    }
    if (viewport) {
      viewport.addEventListener('resize', fitViewport);
      viewport.addEventListener('scroll', fitViewport);
      fitViewport();
    }
    new ResizeObserver(function () {
      if (!state.followLatest || !dom.chatFeed.clientHeight) return;
      if (readerMovedUp()) {
        state.followLatest = false;
        dom.jumpLatestBtn.hidden = false;
        return;
      }
      scrollFeedToBottom();
    }).observe(dom.chatFeed);
  }

  function setMoreMenu(open) {
    dom.moreMenu.hidden = !open;
    dom.moreBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  function syncOverlayAccess() {
    shell.inert = Boolean(currentModal());
    document.querySelectorAll('.modal-overlay').forEach(function (modal) { modal.inert = !dom.authOverlay.hidden; });
  }

  function trapOverlayFocus(e) {
    if (e.key !== 'Tab') return;
    var overlay = currentModal();
    if (!overlay) return;
    var controls = Array.from(overlay.querySelectorAll('button, input, select, textarea, a[href], [tabindex="0"]')).filter(function (el) {
      return !el.disabled && el.tabIndex >= 0 && el.getClientRects().length > 0;
    });
    var first = controls[0];
    var last = controls[controls.length - 1];
    if (!first) return;
    if (!overlay.contains(document.activeElement) || (e.shiftKey && document.activeElement === first)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  function resizeComposer() {
    dom.composerInput.style.height = 'auto';
    dom.composerInput.style.height = Math.min(dom.composerInput.scrollHeight, 180) + 'px';
  }

  async function copyCodeText(text, btn) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      var old = btn.textContent;
      btn.textContent = 'Copied';
      window.setTimeout(function () {
        btn.textContent = old;
      }, 1400);
    } catch (_) {
      showToast('Unable to copy to clipboard', 'error');
    }
  }

  // ------------------------------------------------------------------------
  // Event Listeners
  // ------------------------------------------------------------------------
  function bindAgentShortcuts() {
    var help = dom.shortcutsModal.querySelector('.shortcuts-list');
    [['j / k', 'Next / previous agent'], ['a / d', 'Allow / deny selected request'],
      ['/', 'Focus message input']].forEach(function (pair) {
      var row = document.createElement('div');
      var term = document.createElement('dt');
      var description = document.createElement('dd');
      term.textContent = pair[0];
      description.textContent = pair[1];
      row.append(term, description);
      help.appendChild(row);
    });
    var label = document.createElement('label');
    var enabled = document.createElement('input');
    enabled.type = 'checkbox';
    enabled.checked = true;
    try { enabled.checked = localStorage.getItem('crewtop-single-keys') !== 'off'; } catch (_) {}
    enabled.addEventListener('change', function () {
      try { localStorage.setItem('crewtop-single-keys', enabled.checked ? 'on' : 'off'); } catch (_) {}
    });
    label.append(enabled, ' Enable single-key shortcuts');
    help.before(label);
    document.addEventListener('keydown', function (e) {
      if (!enabled.checked || e.defaultPrevented || e.repeat || e.isComposing || e.keyCode === 229 ||
          e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || currentModal() || e.target.isContentEditable ||
          e.target.closest?.('input, textarea, select, [role="textbox"]')) return;
      if (e.key === 'j' || e.key === 'k') {
        var items = Array.from(dom.agentList.querySelectorAll('.agent-item'));
        if (!items.length) return;
        var index = items.findIndex(function (item) { return item.dataset.agentName === state.selected; });
        var next = index < 0 ? (e.key === 'j' ? 0 : items.length - 1) :
          (index + (e.key === 'j' ? 1 : -1) + items.length) % items.length;
        e.preventDefault();
        selectAgent(items[next].dataset.agentName, false, true);
        items[next].scrollIntoView({ block: 'nearest' });
      } else if (e.key === '/' && !state.disconnected) {
        e.preventDefault();
        setView('agents');
        dom.composerInput.focus();
      } else if ((e.key === 'a' || e.key === 'd') && state.view === 'agents' &&
                 (!mobileLayout.matches || shell.dataset.tab === 'feed')) {
        var action = activeDetail.querySelector('[data-decision="' + (e.key === 'a' ? 'allow' : 'deny') + '"]');
        if (!action || action.disabled || activeDetail.hidden || !state.selected || state.selected === MANAGER_KEY) return;
        e.preventDefault();
        action.click();
      }
    });
  }

  function bindEvents() {
    bindAgentShortcuts();
    Array.from(dom.statusFilter.options).forEach(function (option) {
      if (option.value !== 'all') option.textContent = statusLabel(option.value);
    });
    var chartResizeFrame;
    window.addEventListener('resize', function () {
      window.cancelAnimationFrame(chartResizeFrame);
      chartResizeFrame = window.requestAnimationFrame(function () { if (state.view === 'usage' && state.stats) renderStatsChart(); });
    });
    document.querySelectorAll('[data-view]').forEach(function (button) {
      button.addEventListener('click', function () { setView(button.getAttribute('data-view'), true); });
    });
    document.getElementById('stats-refresh').addEventListener('click', function () { loadStats(); loadQuota(); });
    document.getElementById('stats-columns').addEventListener('click', function (e) {
      var button = e.target.closest('[data-sort]');
      if (!button) return;
      var key = button.getAttribute('data-sort');
      state.statsDescending = state.statsSort === key ? !state.statsDescending : ['tokens', 'cost', 'ctx_pct', 'turns', 'active_seconds', 'started_at'].includes(key);
      state.statsSort = key;
      renderStatsTable();
    });
    document.addEventListener('keydown', trapOverlayFocus);
    bindShell();
    syncOverlayAccess();
    // Sidebar selection & keyboard nav
    dom.agentList.addEventListener('click', function (e) {
      var item = e.target.closest('.agent-item');
      if (!item) return;
      var name = item.getAttribute('data-agent-name');
      if (name) selectAgent(name);
    });

    dom.agentList.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      var items = Array.from(dom.agentList.querySelectorAll('.agent-item'));
      if (!items.length) return;
      var idx = items.indexOf(document.activeElement);
      if (idx === -1) return;
      e.preventDefault();
      var nextIdx = e.key === 'ArrowDown' ? (idx + 1) % items.length : (idx - 1 + items.length) % items.length;
      items[nextIdx].focus();
    });

    dom.showStopped.addEventListener('change', function () {
      state.showStopped = dom.showStopped.checked;
      loadAgents().catch(function (e) { showToast(String(e.message || e), 'error'); });
    });

    dom.statusFilter.addEventListener('change', function () {
      state.statusFilter = dom.statusFilter.value;
      renderSidebar();
      loadAgents().catch(function (err) { showToast(err.message, 'error'); });
    });
    dom.clearFilters.addEventListener('click', function () {
      state.filter = '';
      state.statusFilter = 'all';
      state.showStopped = false;
      dom.agentFilter.value = '';
      dom.statusFilter.value = 'all';
      dom.showStopped.checked = false;
      renderSidebar();
      loadAgents().catch(function (err) { showToast(err.message, 'error'); });
      dom.agentFilter.focus();
    });

    dom.agentFilter.addEventListener('input', function () {
      state.filter = dom.agentFilter.value;
      renderSidebar();
    });

    // New agent buttons & modal
    dom.newAgentBtn.addEventListener('click', openNewAgentModal);
    dom.emptyNewAgentBtn.addEventListener('click', openNewAgentModal);
    dom.stageNewAgentBtn.addEventListener('click', openNewAgentModal);
    dom.fieldBackend.addEventListener('change', updateDependentDropdowns);
    ['name', 'backend', 'cwd'].forEach(function (key) {
      var field = document.getElementById('field-' + key);
      field.addEventListener('blur', function () { validateField(key); });
      field.addEventListener('input', function () {
        if (field.getAttribute('aria-invalid') === 'true') setFieldError(key, '');
      });
    });
    dom.newAgentForm.addEventListener('submit', handleCreateAgent);

    // Stop & Remove
    dom.stopAgentBtn.addEventListener('click', handleStopAgent);
    dom.removeAgentBtn.addEventListener('click', handleRequestRemoveAgent);
    dom.confirmRemoveBtn.addEventListener('click', handleConfirmRemoveAgent);

    // "More" menu: usage, office, theme, shortcuts and filters live one click away
    dom.moreBtn.addEventListener('click', function () { setMoreMenu(dom.moreMenu.hidden); });
    dom.moreMenu.addEventListener('click', function (e) {
      if (e.target.closest('button.menu-item')) setMoreMenu(false);
    });
    document.addEventListener('click', function (e) {
      if (!dom.moreMenu.hidden && !e.target.closest('.menu-wrap')) setMoreMenu(false);
    });
    document.getElementById('office-open-btn').addEventListener('click', function () { dom.officePanel.open = true; });
    document.getElementById('office-toggle').addEventListener('click', function () { dom.officePanel.open = !dom.officePanel.open; });
    // the office reads the manager (not part of /api/agents) and opens a chat through this small bridge
    window.crewtopOffice = {
      manager: function () { return state.manager && state.manager.available ? state.manager : null; },
      select: function (name) { setView('agents'); selectAgent(name || MANAGER_KEY); showTab('feed'); }
    };

    // Optional Manager
    dom.managerOpenBtn.addEventListener('click', handleManagerOpen);

    // Composer
    dom.composerForm.addEventListener('submit', handleSendMessage);
    dom.composerInput.addEventListener('input', resizeComposer);
    dom.composerInput.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey && !e.isComposing) {
        e.preventDefault();
        dom.composerForm.requestSubmit();
      }
    });
    dom.composerAttachBtn.addEventListener('click', function () {
      if (!dom.composerAttachBtn.disabled) dom.composerFileInput.click();
    });
    dom.composerFileInput.addEventListener('change', function () {
      handleFilesAdded('composer', dom.composerFileInput.files);
      dom.composerFileInput.value = '';
    });
    bindDropzone(dom.composerDropzone, 'composer', function () { return dom.composerAttachBtn.disabled; });
    bindImagePaste(dom.composerInput, 'composer', function () { return dom.composerAttachBtn.disabled; });

    // Modal attachments
    dom.modalAttachBtn.addEventListener('click', function () {
      if (!state.creating) dom.modalFileInput.click();
    });
    dom.modalFileInput.addEventListener('change', function () {
      handleFilesAdded('modal', dom.modalFileInput.files);
      dom.modalFileInput.value = '';
    });
    bindDropzone(dom.modalDropzone, 'modal', function () { return state.creating; });
    bindImagePaste(dom.fieldTask, 'modal', function () { return state.creating; });

    // Folder picker
    dom.cwdBrowseBtn.addEventListener('click', function () {
      if (state.folderPicker.open) closeFolderPicker();
      else openFolderPicker();
    });
    dom.fpUpBtn.addEventListener('click', function () {
      if (state.folderPicker.parent) loadFolder(state.folderPicker.parent);
    });
    dom.fpCloseBtn.addEventListener('click', function () {
      closeFolderPicker();
      dom.cwdBrowseBtn.focus();
    });
    dom.fpUseBtn.addEventListener('click', function () {
      var chosen = state.folderPicker.path || '.';
      dom.fieldCwd.value = chosen;
      saveRecentFolder(chosen);
      setFieldError('cwd', '');
      closeFolderPicker();
      dom.fieldCwd.focus();
    });

    // Skills view
    dom.skillsRefresh.addEventListener('click', function () { loadSkills(); });
    dom.skillsSearch.addEventListener('input', function () {
      state.skillsQuery = dom.skillsSearch.value;
      renderSkills();
    });
    dom.skillsCwd.addEventListener('input', function () { state.skillsCwdTouched = true; });
    dom.skillsCwd.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        loadSkills();
      }
    });
    dom.skillsCwdApply.addEventListener('click', function () { loadSkills(); });

    // Workspace header & Changes panel
    dom.workspaceSwitchBtn.addEventListener('click', openWorkspaceModal);
    dom.wsSwitchForm.addEventListener('submit', function (e) {
      e.preventDefault();
      switchWorkspace(dom.wsPathInput.value);
    });
    dom.wsFpUpBtn.addEventListener('click', function () {
      if (state.wsPicker.parent) loadWsFolder(state.wsPicker.parent);
    });
    dom.wsFpUseBtn.addEventListener('click', function () {
      switchWorkspace(state.wsPicker.path || dom.wsPathInput.value);
    });
    dom.changesToggleBtn.addEventListener('click', function () { setChangesOpen(!state.changesOpen); });
    dom.changesCloseBtn.addEventListener('click', function () { setChangesOpen(false); });
    dom.changesRefreshBtn.addEventListener('click', function () { loadChanges(); });
    dom.diffCloseBtn.addEventListener('click', function () {
      state.selectedDiffPath = null;
      state.diffData = null;
      renderChangesPanel();
    });

    // Chat feed scroll & code copy (passive + rAF-batched + load older on scroll up)
    var feedScrollRaf = 0;
    dom.chatFeed.addEventListener('scroll', function () {
      if (feedScrollRaf) return;
      feedScrollRaf = window.requestAnimationFrame(function () {
        feedScrollRaf = 0;
        if (!dom.chatFeed.clientHeight) return;
        var meta = state.feedMeta.get(state.selected);
        if (!meta) return;
        if (meta.detached && isNearBottom(dom.chatFeed)) {
          var anchor = captureAnchor();
          var end = Math.min(meta.end + FEED_PAGE_SIZE, state.feeds.get(state.selected).length);
          paintWindow(state.selected, Math.max(meta.start, end - FEED_WINDOW), end);
          restoreAnchor(anchor);
        }
        var nearBottom = !meta.detached && isNearBottom(dom.chatFeed);
        if (nearBottom) state.pinnedTop = dom.chatFeed.scrollTop;
        if (state.followLatest !== nearBottom) {
          state.followLatest = nearBottom;
          if (nearBottom) meta.unseen.clear();
          updateJump(meta);
        }
        if (dom.chatFeed.scrollTop < 180 && state.selected) {
          if (meta.hasMore && !meta.loadingOlder) {
            loadOlderMessages(state.selected);
          }
        }
      });
    }, { passive: true });

    document.addEventListener('visibilitychange', function () {
      syncBackgroundTimers();
      if (document.hidden) {
        window.clearInterval(countdown);
        window.clearTimeout(state.wsReconnectTimer);
        state.wsReconnectTimer = null;
        return;
      }
      if (state.unauthorized || state.bootstrapping) return;
      var target = deferredFeedRefresh;
      deferredFeedRefresh = null;
      if (state.disconnected) {
        connectWebSocket();
        return;
      }
      if (target && target === state.selected) loadFeed(target).catch(function () {});
      loadQuota();
      loadStats();
      if (state.view === 'usage') {
        tickClock();
        loadUsage().catch(function () {});
      }
    });
    dom.jumpLatestBtn.addEventListener('click', function () {
      scrollFeedToBottom();
      dom.chatFeed.focus();
    });
    dom.chatFeed.addEventListener('click', function (e) {
      var btn = e.target.closest('.md-copy-btn');
      if (!btn) return;
      var block = btn.closest('.md-code-block');
      var codeEl = block && block.querySelector('pre code');
      if (codeEl) copyCodeText(codeEl.textContent || '', btn);
    });

    // F-key bar: click or press the key to trigger the existing control
    function pressKey(btn) {
      if (btn.disabled) return;
      var target = document.getElementById(btn.getAttribute('data-click'));
      // skip when a modal is open or the control is currently not shown
      if (!target || document.getElementById('app-shell').inert || (target.offsetParent === null && !target.closest('.sidebar'))) return;
      if (target === dom.agentFilter) focusAgentSearch();
      else target.click();
    }
    document.getElementById('fkeys').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-click]');
      if (btn) pressKey(btn);
    });
    document.addEventListener('keydown', function (e) {
      if (e.defaultPrevented || e.isComposing || e.repeat || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || currentModal()) return;
      var btn = Array.from(document.querySelectorAll('#fkeys [data-key]')).find(function (el) { return el.getAttribute('data-key') === e.key; });
      if (!btn) return;
      if (btn.disabled) return;
      e.preventDefault();
      pressKey(btn);
    });

    // Modal close buttons & backdrop clicks
    document.querySelectorAll('[data-close-modal]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var id = btn.getAttribute('data-close-modal');
        var modal = id && document.getElementById(id);
        if (modal) closeModal(modal);
      });
    });

    [dom.newAgentModal, dom.confirmRemoveModal, dom.commandModal, dom.shortcutsModal, dom.quotaModal, dom.workspaceModal].forEach(function (modal) {
      modal.addEventListener('click', function (e) {
        if (e.target === modal) closeModal(modal);
      });
    });

    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      if (!dom.authOverlay.hidden) return;
      if (!dom.moreMenu.hidden) { setMoreMenu(false); dom.moreBtn.focus(); }
      else if (currentModal()) closeModal(currentModal());
      else if (state.changesOpen) setChangesOpen(false);
      else if (dom.officePanel.open) dom.officePanel.open = false;
    });

    // 401 retry
    dom.authRetryBtn.addEventListener('click', function () {
      hideUnauthorized();
      bootstrap();
    });
    dom.dashboardRetry.addEventListener('click', bootstrap);
    document.getElementById('command-open-btn').addEventListener('click', openCommands);
    document.getElementById('shortcuts-open-btn').addEventListener('click', openShortcuts);
    dom.commandInput.addEventListener('input', renderCommands);
    dom.commandInput.addEventListener('keydown', function (e) {
      if (e.isComposing) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (commandItems.length) markCommand((commandIndex + (e.key === 'ArrowDown' ? 1 : -1) + commandItems.length) % commandItems.length);
      } else if (e.key === 'Enter') {
        e.preventDefault();
        runCommand(commandIndex);
      }
    });
    document.addEventListener('keydown', function (e) {
      if (e.isComposing || e.repeat) return;
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (!dom.commandModal.hidden) closeModal(dom.commandModal);
        else openCommands();
      } else if (e.key === '?' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.closest('input, textarea, select, [contenteditable="true"]') && !currentModal()) {
        e.preventDefault();
        openShortcuts();
      }
    });
    bindTooltips();
    updateActionBar();
  }

  function bindTooltips() {
    var tooltip = document.getElementById('control-tooltip');
    var owner = null;
    function hide() {
      tooltip.hidden = true;
      if (owner) owner.removeAttribute('aria-describedby');
      owner = null;
    }
    function show(e) {
      var button = e.target.closest('button.icon-btn, button.composer-send, .toast button');
      if (!button || button.disabled || !button.getClientRects().length) return;
      hide();
      owner = button;
      tooltip.textContent = button.getAttribute('title') || button.getAttribute('aria-label');
      if (!tooltip.textContent) return;
      button.setAttribute('aria-describedby', 'control-tooltip');
      tooltip.hidden = false;
      var rect = button.getBoundingClientRect();
      tooltip.style.left = Math.max(12, Math.min(window.innerWidth - tooltip.offsetWidth - 12, rect.left + rect.width / 2 - tooltip.offsetWidth / 2)) + 'px';
      tooltip.style.top = Math.max(8, rect.bottom + tooltip.offsetHeight + 12 > window.innerHeight ? rect.top - tooltip.offsetHeight - 8 : rect.bottom + 8) + 'px';
    }
    document.addEventListener('pointerover', show);
    document.addEventListener('focusin', show);
    document.addEventListener('pointerout', hide);
    document.addEventListener('focusout', hide);
    document.addEventListener('click', hide);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); });
    window.addEventListener('resize', hide);
  }

  // ------------------------------------------------------------------------
  // Bootstrap
  // ------------------------------------------------------------------------
  async function bootstrap() {
    if (state.bootstrapping) return;
    state.bootstrapping = true;
    dom.dashboardNotice.hidden = false;
    dom.dashboardNotice.removeAttribute('data-tone');
    dom.dashboardNoticeText.textContent = 'Loading your workspace…';
    dom.dashboardRetry.hidden = true;
    renderSidebar();
    try {
      var results = await Promise.allSettled([loadMeta(), loadAgents(), loadWorkspace()]);
      if (state.unauthorized) return;
      var failure = results.find(function (result) { return result.status === 'rejected'; });
      if (failure) throw failure.reason;
      dom.dashboardNotice.hidden = true;
      probeManager();
      loadStats();
      loadQuota();
      connectWebSocket();
      startUsagePolling();
    } catch (err) {
      if (!(err instanceof AuthError)) {
        showDashboardError(err);
        connectWebSocket();
        startUsagePolling();
      }
    } finally {
      state.bootstrapping = false;
      renderSidebar();
    }
  }

  initTheme();
  bindEvents();
  syncBackgroundTimers();
  bootstrap();
})();
