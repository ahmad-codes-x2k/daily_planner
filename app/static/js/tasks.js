async function refreshTasks() {
  if (!document.getElementById("taskTableBody")) return;
  const params = new URLSearchParams();
  const date = document.getElementById("taskDateFilter")?.value;
  if (date) params.set("date", date);
  const search = document.getElementById("taskSearch")?.value;
  if (search) params.set("search", search);
  const status = document.getElementById("taskStatusFilter")?.value;
  if (status) params.set("status", status);
  const priority = document.getElementById("taskPriorityFilter")?.value;
  if (priority) params.set("priority", priority);
  const tasks = await api(`/api/tasks?${params}`);
  const body = document.getElementById("taskTableBody");
  body.innerHTML = tasks.length ? tasks.map(task => `
    <tr>
      <td><span class="task-check ${task.status === "Completed" ? "checked" : ""}" data-task-id="${task.id}"><i class="fa-solid fa-check"></i></span></td>
      <td><strong>${escapeHtml(task.task_name)}</strong><div class="task-meta">${escapeHtml(task.description || "")}</div></td>
      <td><span class="category-dot" style="background:${task.category_color}"></span>${escapeHtml(task.category)}</td>
      <td>${task.task_date}</td><td>${task.start_time || "—"}${task.end_time ? " – "+task.end_time : ""}</td>
      <td><span class="priority ${task.priority}">${task.priority}</span></td>
      <td><span class="status ${task.status}">${task.status}</span></td>
      <td><button class="row-actions edit-task" data-id="${task.id}" title="Edit"><i class="fa-solid fa-pen"></i></button><button class="row-actions delete-task" data-id="${task.id}" title="Delete"><i class="fa-solid fa-trash"></i></button></td>
    </tr>`).join("") : `<tr><td colspan="8"><div class="empty-state">No tasks found</div></td></tr>`;
  const mobile = document.getElementById("mobileTaskList");
  if (mobile) {
    mobile.innerHTML = tasks.length ? tasks.map(task => `
      <article class="mobile-task-card ${task.status === "Completed" ? "completed" : ""}">
        <span class="task-check ${task.status === "Completed" ? "checked" : ""}" data-task-id="${task.id}" role="checkbox" aria-checked="${task.status === "Completed"}" aria-label="Toggle ${escapeHtml(task.task_name)}"><i class="fa-solid fa-check"></i></span>
        <div class="mobile-task-main">
          <strong>${escapeHtml(task.task_name)}</strong>
          <div class="mobile-task-meta"><span>${task.start_time || "Anytime"}${task.end_time ? " – "+task.end_time : ""}</span><span class="category-dot" style="background:${task.category_color}"></span>${escapeHtml(task.category)}</div>
        </div>
        <div class="mobile-task-actions">
          <span class="priority ${task.priority}">${task.priority}</span>
          <button class="row-actions edit-task" data-id="${task.id}" aria-label="Edit ${escapeHtml(task.task_name)}"><i class="fa-solid fa-pen"></i></button>
          <button class="row-actions delete-task" data-id="${task.id}" aria-label="Delete ${escapeHtml(task.task_name)}"><i class="fa-solid fa-trash"></i></button>
        </div>
      </article>`).join("") : `<div class="empty-state"><i class="fa-regular fa-list-check fa-2x mb-2"></i><p>No tasks found</p></div>`;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  if (!document.getElementById("taskTableBody")) return;
  document.getElementById("taskDateFilter").value = todayISO();
  ["taskSearch","taskDateFilter","taskStatusFilter","taskPriorityFilter"].forEach(id => document.getElementById(id)?.addEventListener(id === "taskSearch" ? "input" : "change", refreshTasks));
  document.addEventListener("click", async event => {
    const edit = event.target.closest(".edit-task");
    if (edit) {
      try {
        const tasks = await api(`/api/tasks`);
        const task = tasks.find(item => String(item.id) === String(edit.dataset.id));
        if (!task) return;
        const form = document.getElementById("taskForm");
        form.querySelector("[name='id']").value = task.id;
        form.querySelector("[name='task_name']").value = task.task_name;
        form.querySelector("[name='description']").value = task.description;
        form.querySelector("[name='task_date']").value = task.task_date;
        form.querySelector("[name='start_time']").value = task.start_time;
        form.querySelector("[name='end_time']").value = task.end_time;
        form.querySelector("[name='priority']").value = task.priority;
        form.querySelector("[name='recurrence']").value = task.recurrence;
        form.querySelector("[name='category_id']").value = task.category_id || "";
        form.querySelector(".modal-title").textContent = "Edit task";
        bootstrap.Modal.getOrCreateInstance(document.getElementById("taskModal")).show();
      } catch (error) { toast(error.message, "error"); }
    }
    const remove = event.target.closest(".delete-task");
    if (remove && confirm("Delete this task?")) {
      api(`/api/tasks/${remove.dataset.id}`, {method:"DELETE"}).then(async result => {
        if (result.offline) return;
        toast("Task deleted");
        await refreshTasks();
        await refreshDashboard();
        await refreshDatabaseStatus();
      }).catch(error => toast(error.message, "error"));
    }
  });
  refreshTasks().catch(error => toast(error.message, "error"));
});
