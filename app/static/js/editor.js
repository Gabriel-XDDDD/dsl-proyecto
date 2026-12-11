const editor = document.querySelector("#template-editor");
const visualForm = document.querySelector("#visual-form");
const preview = document.querySelector("#report-preview");
const previewError = document.querySelector("#preview-error");
const previewStatus = document.querySelector("#preview-status");
const editorStatus = document.querySelector("#editor-status");
const saveButton = document.querySelector("#save-button");
const roleSelector = document.querySelector("#role-selector");
const reportLink = document.querySelector("#report-link");
const dataFile = document.querySelector("#data-file");
const importStatus = document.querySelector("#import-status");
const reportId = document.body.dataset.reportId;

let previewTimer;
let previewController;
let requestNumber = 0;
let savedSource = editor.value;
let savedVisual = JSON.stringify(collectVisualData());
let codeDirty = false;
let visualDirty = false;

function collectVisualData() {
  const fields = new FormData(visualForm);
  return {
    title: fields.get("title"),
    category: fields.get("category"),
    description: fields.get("description"),
    currency: fields.get("currency"),
    company: { name: fields.get("company_name"), area: fields.get("company_area") },
    period: { start: fields.get("period_start"), end: fields.get("period_end") },
  };
}

function setPreviewState(label, state = "") {
  previewStatus.textContent = label;
  previewStatus.className = `preview-status ${state}`.trim();
}

function setEditorState(label) {
  editorStatus.textContent = label;
}

function updateDirtyState() {
  codeDirty = editor.value !== savedSource;
  visualDirty = JSON.stringify(collectVisualData()) !== savedVisual;
  const dirty = codeDirty || visualDirty;
  setEditorState(dirty ? "Cambios sin guardar" : "Sin cambios");
  const canSave = roleSelector.value === "admin";
  saveButton.disabled = !canSave || !dirty;
  saveButton.title = canSave ? "" : "Solo el administrador puede guardar cambios";
}

function updateReportLink() {
  const url = new URL(reportLink.href);
  url.searchParams.set("role", roleSelector.value);
  reportLink.href = url;
}

async function responseBody(response) {
  try { return await response.json(); } catch { return {}; }
}

async function renderPreview() {
  const currentRequest = ++requestNumber;
  previewController?.abort();
  previewController = new AbortController();
  setPreviewState("Actualizando…");

  try {
    const response = await fetch(`/api/reports/${reportId}/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        template: editor.value,
        role: roleSelector.value,
        data: collectVisualData(),
      }),
      signal: previewController.signal,
    });
    const result = await responseBody(response);
    if (currentRequest !== requestNumber) return;
    if (!response.ok) {
      previewError.textContent = result.error || "No se pudo renderizar el reporte.";
      previewError.hidden = false;
      setPreviewState("Revisar datos", "is-error");
      return;
    }
    previewError.hidden = true;
    preview.removeAttribute("src");
    preview.srcdoc = result.html;
    setPreviewState("Actualizada", "is-success");
  } catch (error) {
    if (error.name === "AbortError" || currentRequest !== requestNumber) return;
    previewError.textContent = "No se pudo conectar con el servidor.";
    previewError.hidden = false;
    setPreviewState("Sin conexión", "is-error");
  }
}

function schedulePreview() {
  updateDirtyState();
  clearTimeout(previewTimer);
  previewTimer = setTimeout(renderPreview, 350);
}

document.querySelectorAll(".workspace-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".workspace-tab").forEach((item) => item.classList.toggle("is-active", item === tab));
    document.querySelectorAll(".editing-panel").forEach((panel) => {
      const active = panel.id === tab.dataset.panel;
      panel.hidden = !active;
      panel.classList.toggle("is-active", active);
    });
  });
});

visualForm.addEventListener("input", schedulePreview);
visualForm.addEventListener("change", schedulePreview);
editor.addEventListener("input", schedulePreview);

editor.addEventListener("keydown", (event) => {
  if (event.key !== "Tab") return;
  event.preventDefault();
  editor.setRangeText("  ", editor.selectionStart, editor.selectionEnd, "end");
  editor.dispatchEvent(new Event("input"));
});

roleSelector.addEventListener("change", () => {
  updateReportLink();
  updateDirtyState();
  renderPreview();
});

async function saveChanges() {
  if (saveButton.disabled || !visualForm.reportValidity()) return;
  saveButton.disabled = true;
  setEditorState("Guardando…");
  const visualData = collectVisualData();

  try {
    if (visualDirty) {
      const dataResponse = await fetch(`/api/reports/${reportId}/data`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ data: visualData, role: roleSelector.value }),
      });
      const dataResult = await responseBody(dataResponse);
      if (!dataResponse.ok) throw new Error(dataResult.error || "No se pudieron guardar los datos.");
    }
    if (codeDirty) {
      const templateResponse = await fetch(`/api/reports/${reportId}/template`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ template: editor.value, role: roleSelector.value }),
      });
      const templateResult = await responseBody(templateResponse);
      if (!templateResponse.ok) throw new Error(templateResult.error || "No se pudo guardar la plantilla.");
    }
    savedSource = editor.value;
    savedVisual = JSON.stringify(visualData);
    setEditorState("Guardado");
  } catch (error) {
    setEditorState(error.message);
  } finally {
    updateDirtyState();
  }
}

saveButton.addEventListener("click", saveChanges);

dataFile.addEventListener("change", async () => {
  const [file] = dataFile.files;
  if (!file) return;
  importStatus.className = "import-status";
  importStatus.textContent = `Importando ${file.name}…`;
  const formData = new FormData();
  formData.append("file", file);
  formData.append("role", roleSelector.value);
  formData.append("title", file.name.replace(/\.(xlsx|xlsm|csv|json)$/i, ""));
  try {
    const response = await fetch("/api/reports/import-data", { method: "POST", body: formData });
    const result = await responseBody(response);
    if (!response.ok) throw new Error(result.error || "No se pudo importar el archivo.");
    importStatus.classList.add("is-success");
    importStatus.textContent = "Importado. Abriendo el nuevo reporte…";
    window.location.assign(result.editor_url);
  } catch (error) {
    importStatus.classList.add("is-error");
    importStatus.textContent = error.message;
  }
});

document.addEventListener("keydown", (event) => {
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") return;
  event.preventDefault();
  saveChanges();
});

window.addEventListener("beforeunload", (event) => {
  if (!codeDirty && !visualDirty) return;
  event.preventDefault();
  event.returnValue = "";
});

if (roleSelector.value !== "admin") {
  visualForm.querySelectorAll("input, textarea, select").forEach((field) => { field.disabled = true; });
  dataFile.disabled = true;
}
updateDirtyState();
