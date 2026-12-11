const editor = document.querySelector("#template-editor");
const preview = document.querySelector("#report-preview");
const previewError = document.querySelector("#preview-error");
const previewStatus = document.querySelector("#preview-status");
const editorStatus = document.querySelector("#editor-status");
const saveButton = document.querySelector("#save-button");
const roleSelector = document.querySelector("#role-selector");
const reportLink = document.querySelector("#report-link");
const reportId = document.body.dataset.reportId;

let previewTimer;
let requestNumber = 0;
let previewController;
let savedSource = editor.value;
let hasUnsavedChanges = false;

function setPreviewState(label, state = "") {
  previewStatus.textContent = label;
  previewStatus.className = `status ${state}`.trim();
}

function setEditorState(label) {
  editorStatus.textContent = label;
}

function updateSaveButton() {
  const canSave = roleSelector.value === "admin";
  saveButton.disabled = !canSave || !hasUnsavedChanges;
  saveButton.title = canSave ? "" : "Solo el administrador puede guardar plantillas";
}

function updateReportLink() {
  const url = new URL(reportLink.href);
  url.searchParams.set("role", roleSelector.value);
  reportLink.href = url;
}

async function responseBody(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

async function renderPreview() {
  const currentRequest = ++requestNumber;
  previewController?.abort();
  previewController = new AbortController();
  setPreviewState("Renderizando…");

  try {
    const response = await fetch(`/api/reports/${reportId}/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ template: editor.value, role: roleSelector.value }),
      signal: previewController.signal,
    });
    const result = await responseBody(response);

    if (currentRequest !== requestNumber) return;

    if (!response.ok) {
      previewError.textContent = result.error || "No se pudo renderizar la plantilla.";
      previewError.hidden = false;
      setPreviewState("Error de plantilla", "status--error");
      return;
    }

    previewError.hidden = true;
    preview.srcdoc = result.html;
    setPreviewState("Actualizada", "status--success");
  } catch (error) {
    if (error.name === "AbortError" || currentRequest !== requestNumber) return;
    previewError.textContent = "No se pudo conectar con el servidor.";
    previewError.hidden = false;
    setPreviewState("Sin conexión", "status--error");
  }
}

editor.addEventListener("input", () => {
  hasUnsavedChanges = editor.value !== savedSource;
  setEditorState(hasUnsavedChanges ? "Cambios sin guardar" : "Sin cambios");
  updateSaveButton();
  clearTimeout(previewTimer);
  previewTimer = setTimeout(renderPreview, 400);
});

roleSelector.addEventListener("change", () => {
  updateSaveButton();
  updateReportLink();
  renderPreview();
});

editor.addEventListener("keydown", (event) => {
  if (event.key !== "Tab") return;
  event.preventDefault();
  const start = editor.selectionStart;
  const end = editor.selectionEnd;
  editor.setRangeText("  ", start, end, "end");
  editor.dispatchEvent(new Event("input"));
});

async function saveTemplate() {
  if (saveButton.disabled) return;
  const sourceToSave = editor.value;
  saveButton.disabled = true;
  setEditorState("Guardando…");

  try {
    const response = await fetch(`/api/reports/${reportId}/template`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ template: sourceToSave, role: roleSelector.value }),
    });
    const result = await responseBody(response);

    if (!response.ok) {
      setEditorState(result.error || "No se pudo guardar");
      return;
    }

    savedSource = sourceToSave;
    hasUnsavedChanges = editor.value !== savedSource;
    setEditorState(hasUnsavedChanges ? "Cambios sin guardar" : "Guardada");
  } catch {
    setEditorState("No se pudo conectar con el servidor");
  } finally {
    updateSaveButton();
  }
}

saveButton.addEventListener("click", saveTemplate);

document.addEventListener("keydown", (event) => {
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") return;
  event.preventDefault();
  saveTemplate();
});

window.addEventListener("beforeunload", (event) => {
  if (!hasUnsavedChanges) return;
  event.preventDefault();
  event.returnValue = "";
});

updateSaveButton();
renderPreview();
