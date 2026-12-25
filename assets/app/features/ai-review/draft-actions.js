export function draftActions(editor) {
  const call = (method, ...args) => editor()?.[method]?.(...args);
  return {
    draftReload: () => call('reload'), draftRetry: () => call('reloadDetail'), draftReloadDetail: () => call('reloadDetail'),
    draftFilter: ({ arg, el }) => call('filter', el?.value || arg), draftOpen: ({ arg }) => call('open', arg),
    draftNavigate: ({ arg }) => call('navigate', arg), draftToggleQueue: () => call('toggleQueue'), draftToggleSource: () => call('toggleSource'),
    draftWorkspace: ({ arg }) => call('workspaceMode', arg), draftEditBlock: ({ arg }) => call('editBlock', arg), draftEditImage: ({ arg }) => call('editImage', arg),
    draftBlockMenu: ({ arg, el }) => call('blockMenu', arg, el), draftQueueMenu: ({ el }) => call('queueMenu', el),
    draftLocateIssue: () => call('locateIssue'), draftEditFields: () => call('editFields'), draftField: ({ arg, el }) => call('field', arg, el.value),
    draftLabels: ({ el }) => call('openLabels', el), draftSourceAdd: () => call('sourceAdd'), draftSourceRemove: ({ arg }) => call('sourceRemove', arg),
    draftPreviewSource: ({ arg }) => call('previewSource', arg), draftBlockText: ({ arg, el }) => call('blockField', arg, 'text', el.value),
    draftBlockNote: ({ arg, el }) => call('blockField', arg, 'note', el.value), draftAddText: ({ arg }) => call('addBlock', arg, 'text'),
    draftAddImage: ({ arg, el }) => call('addImage', arg, el), draftWhole: ({ arg }) => call('whole', arg),
    draftCanvasImage: ({ arg }) => call('canvasImage', arg),
    draftCanvasBlock: ({ arg, el }) => call('canvasBlock', arg ?? el.value), draftDrawSection: ({ arg }) => call('drawSection', arg),
    draftNewBox: ({ arg }) => editor()?.canvas?.newTarget(arg), draftZoom: ({ arg }) => editor()?.canvas?.zoom(arg),
    draftClearBox: ({ arg }) => call('clearBox', arg),
    draftExtract: ({ arg }) => call('extract', arg),
    draftCleanup: () => call('cleanup'), draftSave: () => call('save'), draftCommit: ({ event }) => { if (!(event?.detail > 1)) return call('commit'); },
    draftDiscard: () => call('discard'), draftQuestion: () => call('openQuestion'),
    draftEditor: ({ arg }) => call('editor', arg), draftCandidates: () => call('candidates'),
    draftEntrySwitch: ({ arg }) => call('entrySwitch', arg),
  };
}
