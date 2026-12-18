export function newQuickState() {
  return {
    form: { subject: '', category: '', difficulty: '5', related: '', question: '', answer: '', cause: '' },
    images: { q: [], a: [] }, labels: [], target: 'q', answerOpen: false, nextImageId: 0, result: null,
    manual: {}, candidates: {}, fieldSource: {},
  };
}

export function createPayload(state) {
  const form = state.form;
  const subject = String(form.subject || '').trim();
  const category = String(form.category || '').trim();
  if (!subject || !category) return { ok: false, error: '请填写科目和分类' };
  return { ok: true, data: {
    subject, category, difficulty: Number(form.difficulty) || 5,
    related_tags: String(form.related || '').split(/[,，]/).map(tag => tag.trim()).filter(Boolean),
    labels: [...new Set(state.labels)],
    question_text: String(form.question || '').trim(), answer_text: String(form.answer || '').trim(),
    cause: String(form.cause || '').trim(),
    question_images: state.images.q.map(image => ({ data: image.dataUrl })),
    answer_images: state.images.a.map(image => ({ data: image.dataUrl })),
  } };
}

export { mergeClassification } from '../../domain/create-form.js';

export function afterCreate(state) {
  return { ...state, form: { ...state.form, question: '', answer: '', cause: '' }, images: { q: [], a: [] }, answerOpen: false,
    manual: { ...state.manual, question: false, answer: false, cause: false }, candidates: {}, fieldSource: {} };
}
