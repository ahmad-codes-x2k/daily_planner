const todayISO = () => {
  const now = new Date();
  const offset = now.getTimezoneOffset();
  return new Date(now.getTime() - offset * 60000).toISOString().slice(0,10);
};

function toast(message, type="success") {
  const container = document.getElementById("toastContainer");
  if (!container) return;
  const el = document.createElement("div");
  el.className = `toast align-items-center text-bg-${type === "error" ? "danger" : "success"} border-0 show`;
  el.innerHTML = `<div class="d-flex"><div class="toast-body">${message}</div><button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
  container.appendChild(el);
  setTimeout(() => el.remove(), 4000);
}

async function api(url, options={}) {
  const loader = document.getElementById("loadingIndicator");
  if (loader) loader.hidden = false;
  const method = (options.method || "GET").toUpperCase();
  if (!navigator.onLine && ["POST","PUT","PATCH","DELETE"].includes(method)) {
    const queue = JSON.parse(localStorage.getItem("dailyPlannerPendingChanges") || "[]");
    queue.push({
      key: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      url,
      method,
      body: options.body ? JSON.parse(options.body) : {},
      queuedAt: new Date().toISOString(),
    });
    localStorage.setItem("dailyPlannerPendingChanges", JSON.stringify(queue));
    showOfflineState();
    toast("Saved offline. It will be sent to Google Sheets when connection returns.");
    if (loader) loader.hidden = true;
    return {offline: true, queued: true};
  }
  try {
    const response = await fetch(url, options);
    let data = {};
    try { data = await response.json(); } catch (_) {}
    if (!response.ok) throw new Error(data.error || "Request failed");
    return data;
  } finally {
    if (loader) loader.hidden = true;
  }
}

function updateClock() {
  const now = new Date();
  document.getElementById("liveClock").textContent = now.toLocaleTimeString([], {hour:"2-digit", minute:"2-digit", second:"2-digit"});
  document.getElementById("currentDate").textContent = now.toLocaleDateString([], {weekday:"long", month:"long", day:"numeric", year:"numeric"});
  const hour = now.getHours();
  const period = document.getElementById("dayPeriod");
  if (period) period.textContent = hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening";
}

async function loadCategories() {
  const categories = await api("/api/categories");
  const select = document.getElementById("categorySelect");
  if (select) {
    select.innerHTML = `<option value="">Uncategorized</option>` + categories.map(c => `<option value="${c.id}">${c.category_name}</option>`).join("");
  }
  const list = document.getElementById("categoryList");
  if (list) list.innerHTML = categories.map(c => `<span class="category-chip"><span class="category-dot" style="background:${c.category_color}"></span>${c.category_name}</span>`).join("");
  return categories;
}

async function refreshDatabaseStatus() {
  try {
    const status = await api("/api/database/status");
    const warning = document.getElementById("storageWarning");
    if (warning) warning.hidden = true;
    const topStatus = document.getElementById("databaseStatus");
    if (topStatus) {
      topStatus.innerHTML = `<i class="fa-solid fa-table-cells"></i><span>${status.status === "Connected" ? "Sheets connected" : "Sheets unavailable"}</span>`;
      topStatus.title = `${status.task_count} tasks · ${status.summary_count} daily summaries`;
    }
    const details = document.getElementById("databaseStatusDetails");
    if (details) {
      details.innerHTML = `<strong>${status.status}</strong><br>${status.task_count} tasks · ${status.category_count} categories · ${status.summary_count} daily summaries`;
    }
  } catch (error) {
    const warning = document.getElementById("storageWarning");
    if (warning) {
      warning.textContent = `Google Sheets is unavailable. Planner data cannot be loaded or saved until the connection is configured: ${error.message}`;
      warning.hidden = false;
    }
    const topStatus = document.getElementById("databaseStatus");
    if (topStatus) {
      topStatus.innerHTML = '<i class="fa-solid fa-triangle-exclamation"></i><span>Sheets unavailable</span>';
      topStatus.title = error.message;
    }
    const details = document.getElementById("databaseStatusDetails");
    if (details) details.textContent = error.message;
  }
}

function showDashboardUnavailable(error) {
  ["statTotal", "statCompleted", "statPending", "statMissed", "statProductivity"].forEach(id => {
    const element = document.getElementById(id);
    if (element) element.textContent = "—";
  });
  toast(error.message, "error");
}

async function refreshDashboard() {
  if (!document.getElementById("statTotal")) return;
  const date = todayISO();
  const [stats, tasks, daily, weekly, categories] = await Promise.all([
    api(`/api/dashboard/stats?date=${date}`),
    api(`/api/tasks?date=${date}&sort=time`),
    api(`/api/analytics/daily?date=${date}`),
    api(`/api/analytics/weekly?date=${date}`),
    api("/api/analytics/categories"),
  ]);
  document.getElementById("statTotal").textContent = stats.total_tasks;
  document.getElementById("statCompleted").textContent = stats.completed_tasks;
  document.getElementById("statPending").textContent = stats.pending_tasks;
  document.getElementById("statMissed").textContent = stats.missed_tasks;
  document.getElementById("statProductivity").textContent = `${stats.productivity_percentage}%`;
  createChart("miniGauge", "doughnut", ["Done","Remaining"], [stats.productivity_percentage, 100-stats.productivity_percentage], {cutout:"78%", legend:false, backgroundColor:["#5b5bd6","#e9ecf3"]});
  createChart("dailyChart", "doughnut", daily.labels, daily.values, {cutout:"68%", backgroundColor:["#20b486","#f3b64a","#df5a57"]});
  createChart("weeklyChart", "line", weekly.labels.map(d => new Date(d+"T00:00:00").toLocaleDateString([], {weekday:"short"})), weekly.values, {label:"Productivity %", borderColor:"#5b5bd6", backgroundColor:"rgba(91,91,214,.12)", fill:true});
  createChart("categoryChart", "bar", categories.labels, categories.values, {label:"Tasks", backgroundColor:"#38bdf8", borderColor:"#38bdf8", legend:false});
  renderTodayTasks(tasks);
}

function renderTodayTasks(tasks) {
  const list = document.getElementById("todayTaskList");
  if (!list) return;
  if (!tasks.length) {
    list.innerHTML = `<div class="empty-state"><i class="fa-regular fa-calendar-check fa-2x mb-2"></i><p>No tasks scheduled for today</p></div>`;
    return;
  }
  list.innerHTML = tasks.slice(0,8).map(task => `
    <div class="task-row ${task.status === "Completed" ? "completed" : ""}">
      <span class="task-check ${task.status === "Completed" ? "checked" : ""}" data-task-id="${task.id}" title="Toggle completion"><i class="fa-solid fa-check"></i></span>
      <div><div class="task-name">${escapeHtml(task.task_name)}</div><div class="task-meta">${task.start_time || "Anytime"} · ${task.category}</div></div>
      <div class="actions"><button class="row-actions edit-task" data-id="${task.id}" title="Edit"><i class="fa-solid fa-pen"></i></button></div>
    </div>`).join("");
}

function escapeHtml(value) {
  const el = document.createElement("div");
  el.textContent = value || "";
  return el.innerHTML;
}

async function toggleTask(id, completed) {
  try {
    const result = await api(`/api/tasks/${id}/complete`, {method:"PATCH", headers:{"Content-Type":"application/json"}, body:JSON.stringify({completed})});
    if (result.offline) return;
    await Promise.all([refreshDashboard(), typeof refreshTasks === "function" ? refreshTasks() : Promise.resolve(), typeof refreshSchedule === "function" ? refreshSchedule() : Promise.resolve()]);
    await refreshDatabaseStatus();
  } catch (error) { toast(error.message, "error"); }
}

function showOfflineState() {
  const queue = JSON.parse(localStorage.getItem("dailyPlannerPendingChanges") || "[]");
  const banner = document.getElementById("offlineBanner");
  if (banner) {
    banner.hidden = navigator.onLine && queue.length === 0;
    if (!navigator.onLine) banner.innerHTML = '<i class="fa-solid fa-wifi me-2"></i>Offline mode — changes are queued for Google Sheets';
    else if (queue.length) banner.innerHTML = `<i class="fa-solid fa-cloud-arrow-up me-2"></i>${queue.length} offline change(s) waiting for Google Sheets`;
  }
  const status = document.getElementById("databaseStatus");
  if (status && !navigator.onLine) {
    status.innerHTML = '<i class="fa-solid fa-wifi-slash"></i><span>Offline queue</span>';
  } else if (status && queue.length) {
    status.innerHTML = '<i class="fa-solid fa-cloud-arrow-up"></i><span>Sheets sync pending</span>';
  }
}

let flushingPendingChanges = false;
async function flushPendingChanges() {
  if (!navigator.onLine || flushingPendingChanges) {
    showOfflineState();
    return;
  }
  const queue = JSON.parse(localStorage.getItem("dailyPlannerPendingChanges") || "[]");
  if (!queue.length) return;
  flushingPendingChanges = true;
  const remaining = [];
  try {
    for (const item of queue) {
      try {
        if (item.method === "POST" && item.url === "/api/tasks" && !item.body.task_id) {
          item.body.task_id = window.crypto?.randomUUID
            ? window.crypto.randomUUID()
            : `planner-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        }
        const response = await fetch(item.url, {
          method: item.method,
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(item.body),
        });
        if (!response.ok) throw new Error("Pending change not accepted");
      } catch (_) {
        remaining.push(item);
      }
    }
    localStorage.setItem("dailyPlannerPendingChanges", JSON.stringify(remaining));
    if (!remaining.length) {
      toast("Offline changes saved to Google Sheets");
      await refreshDashboard();
    }
  } finally {
    flushingPendingChanges = false;
    showOfflineState();
  }
}

async function setupTaskModal() {
  const form = document.getElementById("taskForm");
  if (!form) return;
  const dateInput = form.querySelector("[name='task_date']");
  if (dateInput) dateInput.value = todayISO();
  form.addEventListener("submit", async event => {
    event.preventEvent && event.preventDefault();
  });
}

async function loadSettings() {
  try {
    const settings = await api("/api/settings");
    document.documentElement.dataset.theme = settings.theme;
    const themeInput = document.getElementById("darkModeSetting");
    if (themeInput) themeInput.checked = settings.theme === "dark";
    const notifications = document.getElementById("notificationSetting");
    if (notifications) notifications.checked = settings.notification_enabled;
    const reminder = document.getElementById("reminderMinutes");
    if (reminder) reminder.value = settings.reminder_minutes;
  } catch (_) {}
}

document.addEventListener("DOMContentLoaded", () => {
  updateClock();
  setInterval(updateClock, 1000);
  showOfflineState();
  window.addEventListener("offline", showOfflineState);
  window.addEventListener("online", () => {
    showOfflineState();
    flushPendingChanges();
  });
  window.setInterval(() => {
    if (navigator.onLine) flushPendingChanges();
  }, 30000);
  flushPendingChanges();
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/static/service-worker.js").catch(() => {});
  }
  let deferredInstallPrompt = null;
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    deferredInstallPrompt = event;
    const installButton = document.getElementById("installAppBtn");
    if (installButton) installButton.hidden = false;
  });
  document.getElementById("installAppBtn")?.addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    document.getElementById("installAppBtn").hidden = true;
  });
  loadCategories().catch(error => toast(error.message, "error"));
  loadSettings();
  refreshDatabaseStatus();
  refreshDashboard().catch(showDashboardUnavailable);
  document.getElementById("menuToggle")?.addEventListener("click", () => document.getElementById("sidebar").classList.toggle("open"));
  document.querySelector(".bottom-nav .bottom-add")?.addEventListener("click", event => {
    if (!document.getElementById("taskModal")) {
      event.preventDefault();
      window.location.href = "/tasks";
    }
  });
  document.querySelectorAll(".theme-toggle").forEach(button => button.addEventListener("click", async () => {
    const dark = document.documentElement.dataset.theme !== "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    await fetch("/api/settings", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({theme:dark ? "dark":"light"})}).catch(()=>{});
    refreshDashboard().catch(showDashboardUnavailable);
  }));
  document.addEventListener("click", event => {
    const check = event.target.closest(".task-check");
    if (check) toggleTask(check.dataset.taskId, !check.classList.contains("checked"));
  });
  setupTaskModal();

  const form = document.getElementById("taskForm");
  if (form) form.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    data.category_id = data.category_id || "";
    if (!data.id && !data.task_id) {
      data.task_id = window.crypto?.randomUUID
        ? window.crypto.randomUUID()
        : `planner-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    }
    try {
      const result = data.id
        ? await api(`/api/tasks/${data.id}`, {method:"PUT", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)})
        : await api("/api/tasks", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
      if (result.offline) {
        bootstrap.Modal.getInstance(document.getElementById("taskModal"))?.hide();
        form.reset();
        return;
      }
      bootstrap.Modal.getInstance(document.getElementById("taskModal"))?.hide();
      form.reset();
      if (form.querySelector("[name='task_date']")) form.querySelector("[name='task_date']").value = todayISO();
      toast("Task saved");
      await refreshDashboard();
      await refreshDatabaseStatus();
      if (typeof refreshTasks === "function") await refreshTasks();
      if (typeof refreshSchedule === "function") await refreshSchedule();
      if (typeof refreshHistory === "function") await refreshHistory();
      if (typeof refreshAnalytics === "function") await refreshAnalytics();
    } catch (error) { toast(error.message, "error"); }
  });

  const modal = document.getElementById("taskModal");
  modal?.addEventListener("hidden.bs.modal", () => {
    const form = document.getElementById("taskForm");
    form?.reset();
    form?.querySelector("[name='id']").setAttribute("value","");
  });
});

async function refreshAnalytics() {
  if (!document.getElementById("analyticsWeekly")) return;
  const monthInput = document.getElementById("analyticsMonth");
  if (!monthInput.value) monthInput.value = todayISO().slice(0,7);
  const [weekly, monthly, categories, daily] = await Promise.all([
    api("/api/analytics/weekly"),
    api(`/api/analytics/monthly?month=${monthInput.value}`),
    api("/api/analytics/categories"),
    api(`/api/analytics/daily?date=${todayISO()}`),
  ]);
  createChart("analyticsWeekly", "line", weekly.labels.map(d => new Date(d+"T00:00:00").toLocaleDateString([], {weekday:"short", month:"short", day:"numeric"})), weekly.values, {borderColor:"#5b5bd6", backgroundColor:"rgba(91,91,214,.12)", fill:true, legend:false});
  createChart("analyticsMonthly", "line", monthly.labels.map(d => new Date(d+"T00:00:00").getDate()), monthly.values, {borderColor:"#20b486", backgroundColor:"rgba(32,180,134,.10)", fill:true, legend:false});
  createChart("analyticsCategories", "bar", categories.labels, categories.values, {backgroundColor:"#38bdf8", borderColor:"#38bdf8", legend:false});
  createChart("analyticsDaily", "bar", ["Completed","Pending","Missed"], [daily.values[0],daily.values[1],daily.values[2]], {backgroundColor:["#20b486","#f3b64a","#df5a57"], legend:false});

  const values = monthly.values.filter(value => value > 0);
  const average = values.length ? Math.round(values.reduce((sum,value)=>sum+value,0)/values.length) : 0;
  const best = monthly.values.reduce((best,value,index) => value > best.value ? {value,index} : best, {value:-1,index:-1});
  document.getElementById("averageProductivity").textContent = `${average}%`;
  document.getElementById("bestDay").textContent = best.index >= 0 ? new Date(monthly.labels[best.index]+"T00:00:00").toLocaleDateString([], {month:"short",day:"numeric"}) : "—";

  const history = await api(`/api/history?range=30days`);
  document.getElementById("monthCompleted").textContent = history.tasks.filter(t => t.status === "Completed").length;
  document.getElementById("monthMissed").textContent = history.tasks.filter(t => t.status === "Missed").length;
}

async function refreshSchedule() {
  if (!document.getElementById("timeline")) return;
  const dateInput = document.getElementById("scheduleDate");
  if (!dateInput.value) dateInput.value = todayISO();
  const tasks = await api(`/api/tasks?date=${dateInput.value}&sort=time`);
  const timeline = document.getElementById("timeline");
  if (!tasks.length) {
    timeline.innerHTML = `<div class="empty-state"><i class="fa-regular fa-calendar fa-2x mb-2"></i><p>No activities scheduled for this day</p></div>`;
    return;
  }
  const now = new Date();
  const nowMinutes = now.getHours()*60 + now.getMinutes();
  timeline.innerHTML = tasks.map(task => {
    let state = task.status.toLowerCase();
    if (task.status === "Pending" && task.end_time && task.task_date === todayISO()) {
      const [hour,minute] = task.end_time.split(":").map(Number);
      if (hour*60+minute < nowMinutes) state = "missed";
      const [startHour,startMinute] = (task.start_time || "00:00").split(":").map(Number);
      const [endHour,endMinute] = task.end_time.split(":").map(Number);
      if (startHour*60+startMinute <= nowMinutes && nowMinutes <= endHour*60+endMinute) state = "current";
    }
    return `<div class="timeline-item ${state}">
      <div class="timeline-time">${task.start_time ? formatTime(task.start_time) : "Anytime"}<br><small>${task.end_time ? formatTime(task.end_time) : ""}</small></div>
      <div class="timeline-dot"></div>
      <div class="timeline-card"><strong>${escapeHtml(task.task_name)}</strong><span><span class="category-dot" style="background:${task.category_color}"></span>${task.category} · ${task.status}</span></div>
    </div>`;
  }).join("");
}

function formatTime(value) {
  const [hour,minute] = value.split(":").map(Number);
  return new Date(2000,0,1,hour,minute).toLocaleTimeString([], {hour:"numeric",minute:"2-digit"});
}

async function refreshHistory() {
  if (!document.getElementById("historyRange")) return;
  const range = document.getElementById("historyRange").value;
  const params = new URLSearchParams({range});
  if (range === "custom") {
    params.set("start", document.getElementById("historyStart").value || todayISO());
    params.set("end", document.getElementById("historyEnd").value || todayISO());
  }
  const history = await api(`/api/history?${params}`);
  const totals = history.days.reduce((sum,day) => ({
    total:sum.total+day.total_tasks,
    completed:sum.completed+day.completed_tasks,
    pending:sum.pending+day.pending_tasks,
    missed:sum.missed+day.missed_tasks,
  }), {total:0,completed:0,pending:0,missed:0});
  const productivity = totals.total ? Math.round(totals.completed/totals.total*100) : 0;
  document.getElementById("historyKpis").innerHTML = `
    <article class="kpi"><span>Total tasks</span><strong>${totals.total}</strong></article>
    <article class="kpi"><span>Completed</span><strong>${totals.completed}</strong></article>
    <article class="kpi"><span>Pending</span><strong>${totals.pending}</strong></article>
    <article class="kpi"><span>Missed</span><strong>${totals.missed}</strong></article>
    <article class="kpi"><span>Productivity</span><strong>${productivity}%</strong></article>`;
  createChart("historyChart", "line", history.days.map(d => d.date), history.days.map(d => d.productivity_percentage), {borderColor:"#5b5bd6", backgroundColor:"rgba(91,91,214,.12)", fill:true, legend:false});
  document.getElementById("historyTasks").innerHTML = history.tasks.length ? history.tasks.map(task => `
    <div class="task-row ${task.status === "Completed" ? "completed" : ""}">
      <span class="task-check ${task.status === "Completed" ? "checked" : ""}" data-task-id="${task.id}"><i class="fa-solid fa-check"></i></span>
      <div><div class="task-name">${escapeHtml(task.task_name)}</div><div class="task-meta">${task.task_date} · ${task.start_time || "Anytime"} · ${task.category}</div></div>
    </div>`).join("") : `<div class="empty-state">No tasks in this range</div>`;
  window.historyExportRows = history;
}

document.addEventListener("DOMContentLoaded", () => {
  refreshAnalytics().catch(error => toast(error.message, "error"));
  document.getElementById("analyticsMonth")?.addEventListener("change", refreshAnalytics);

  refreshSchedule().catch(error => toast(error.message, "error"));
  document.getElementById("scheduleDate")?.addEventListener("change", refreshSchedule);

  refreshHistory().catch(error => toast(error.message, "error"));
  ["historyRange","historyStart","historyEnd"].forEach(id => document.getElementById(id)?.addEventListener("change", refreshHistory));
  document.getElementById("csvExport")?.addEventListener("click", () => {
    const history = window.historyExportRows;
    if (!history) return;
    const header = ["Date","Task","Category","Priority","Status","Start Time","End Time"];
    const rows = history.tasks.map(t => [t.task_date,t.task_name,t.category,t.priority,t.status,t.start_time,t.end_time]);
    const csv = [header,...rows].map(row => row.map(value => `"${String(value ?? "").replace(/"/g,'""')}"`).join(",")).join("\n");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([csv], {type:"text/csv"}));
    link.download = `daily-planner-history-${todayISO()}.csv`;
    link.click();
  });

  document.getElementById("darkModeSetting")?.addEventListener("change", async event => {
    const theme = event.target.checked ? "dark" : "light";
    document.documentElement.dataset.theme = theme;
    await fetch("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({theme})});
  });
  const notificationSetting = document.getElementById("notificationSetting");
  notificationSetting?.addEventListener("change", async event => {
    if (event.target.checked && "Notification" in window) {
      await Notification.requestPermission();
    }
    await fetch("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({notification_enabled:event.target.checked})});
  });
  document.getElementById("reminderMinutes")?.addEventListener("change", async event => {
    await fetch("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({reminder_minutes:Number(event.target.value)})});
  });
  document.getElementById("categoryForm")?.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.target));
    try {
      await api("/api/categories",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
      event.target.reset();
      await loadCategories();
      toast("Category added");
    } catch(error) { toast(error.message,"error"); }
  });
});
