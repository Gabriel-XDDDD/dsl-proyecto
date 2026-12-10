const editor = document.querySelector("#template-editor");
const preview = document.querySelector("#report-preview");
const previewError = document.querySelector("#preview-error");
const previewStatus = document.querySelector("#preview-status");
const editorStatus = document.querySelector("#editor-status");
const saveButton = document.querySelector("#save-button");
const roleSelector = document.querySelector("#role-selector");
const reportId = document.body.dataset.reportId;

let previewTimer;
let requestNumber = 0;

function setPreviewState(label, state = "") {
  previewStatus.textContent = label;
  previewStatus.className = `status ${state}`.trim();
}

async function renderPreview() {
  const currentRequest = ++requestNumber;
  setPreviewState("Renderizando…");

  const response = await fetch(`/api/reports/${reportId}/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ template: editor.value, role: roleSelector.value }),
  });
  const result = await response.json();

  if (currentRequest !== requestNumber) return;

  if (!response.ok) {
    previewError.textContent = result.error || "No se pudo renderizar la plantilla.";
    previewError.hidden = false;
    setPreviewState("Error de sintaxis", "status--error");
    return;
  }

  previewError.hidden = true;
  preview.srcdoc = result.html;
  setPreviewState("Actualizada", "status--success");
}

editor.addEventListener("input", () => {
  editorStatus.textContent = "Cambios sin guardar";
  clearTimeout(previewTimer);
  previewTimer = setTimeout(renderPreview, 400);
});

roleSelector.addEventListener("change", renderPreview);

editor.addEventListener("keydown", (event) => {
  if (event.key !== "Tab") return;
  event.preventDefault();
  const start = editor.selectionStart;
  const end = editor.selectionEnd;
  editor.setRangeText("  ", start, end, "end");
  editor.dispatchEvent(new Event("input"));
});

saveButton.addEventListener("click", async () => {
  saveButton.disabled = true;
  editorStatus.textContent = "Guardando…";

  const response = await fetch(`/api/reports/${reportId}/template`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ template: editor.value, role: roleSelector.value }),
  });
  const result = await response.json();

  if (response.ok) {
    editorStatus.textContent = "Guardada";
  } else {
    editorStatus.textContent = result.error || "No se pudo guardar";
  }
  saveButton.disabled = false;
});

renderPreview();
