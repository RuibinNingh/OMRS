import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanRefs, provideAiContext, aiContextFor, askAi, registerAsk, setAiAvailable, aiAvailable, refLabel, AI_MAX_REFS }
  from '../../assets/app/domain/ai-context.js';
import { paletteResults } from '../../assets/app/features/palette/index.js';

const fakeDoc = () => { const attrs = {}; return { attrs, documentElement: { setAttribute: (k, v) => { attrs[k] = v; } } }; };

test('ai-context：引用白名单、单行、去重、最多 20 条，与服务端校验一致', () => {
  const refs = cleanRefs([
    { kind: 'question', id: ' Q-1 ' }, { kind: 'question', id: 'Q-1' }, { kind: 'unknown', id: 'x' },
    { kind: 'session', id: 'a\nb' }, { kind: 'filter', id: '' }, { kind: 'filter', id: 'x'.repeat(201) },
    { kind: 'zuoyebang_render', id: 'R-1' }, null, 'bad',
  ]);
  assert.deepEqual(refs, [{ kind: 'question', id: 'Q-1' }, { kind: 'zuoyebang_render', id: 'R-1' }]);
  const many = cleanRefs(Array.from({ length: 30 }, (_, i) => ({ kind: 'question', id: `Q-${i}` })));
  assert.equal(many.length, AI_MAX_REFS);
  assert.equal(refLabel({ kind: 'filter', id: '科目：数学' }), '题库筛选 科目：数学');
});

test('ai-context：页面登记的上下文只在该页生效，卸载后消失；就地引用排在前面', () => {
  const off = provideAiContext('questions', () => [{ kind: 'filter', id: '科目：数学' }]);
  assert.deepEqual(aiContextFor('questions'), { page: 'questions', refs: [{ kind: 'filter', id: '科目：数学' }] });
  assert.equal(aiContextFor('dashboard'), null);
  assert.deepEqual(aiContextFor('questions', [{ kind: 'question', id: 'Q-9' }]).refs.map(ref => ref.id), ['Q-9', '科目：数学']);
  off();
  assert.equal(aiContextFor('questions'), null);
  assert.equal(aiContextFor('Bad Page', [{ kind: 'question', id: 'Q-1' }]), null, '页面 id 不合法时不发上下文');
  const broken = provideAiContext('board', () => { throw new Error('boom'); });
  const log = console.error; console.error = () => {};
  try { assert.equal(aiContextFor('board'), null, '登记函数出错不影响发送'); } finally { console.error = log; broken(); }
});

test('ai-context：未启用时 askAi 不唤起；启用后把清洗过的引用和选项交给侧栏', async () => {
  const doc = fakeDoc();
  const calls = [];
  const off = registerAsk((text, options) => { calls.push([text, options]); return true; });
  setAiAvailable(false, doc);
  assert.equal(doc.attrs['data-ai'], 'off');
  assert.equal(askAi('讲解'), false);
  setAiAvailable(true, doc);
  assert.equal(aiAvailable(), true);
  assert.equal(doc.attrs['data-ai'], 'on');
  assert.equal(askAi('讲解', { refs: [{ kind: 'question', id: 'Q-1' }, { kind: 'x', id: '1' }], fresh: true }), true);
  assert.deepEqual(calls, [['讲解', { refs: [{ kind: 'question', id: 'Q-1' }], send: true, fresh: true }]]);
  off();
  assert.equal(askAi('再问'), false, '侧栏注销后不再唤起');
  setAiAvailable(false, doc);
});

test('命令面板：空输入列出页面与动作；输入时匹配题目，最后一行是「问 AI」', () => {
  const pages = [{ id: 'dashboard', title: '仪表盘' }, { id: 'questions', title: '题目库' }, { id: 'assistant', title: 'AI 助手' }];
  const items = [{ uid: '三角函数1', subject: '数学', category: '三角函数' }, { uid: '函数2', subject: '数学', category: '函数', suspended: true },
    { uid: '热学1', subject: '物理', category: '热学' }];
  const groupOf = id => ({ dashboard: '今天', questions: '题库' })[id] || '';
  const empty = paletteResults('', { pages, items, groupOf, ai: false });
  assert.deepEqual(empty.filter(row => row.type === 'page').map(row => row.id), ['dashboard', 'questions'], '助手未启用时不列助手页');
  assert.ok(!empty.some(row => row.type === 'question' || row.type === 'ai'), '空输入不列题目、不问 AI');
  assert.ok(!empty.some(row => row.id === 'dock'), '助手未启用时不列「打开 AI 侧栏」');
  const typed = paletteResults('函数', { pages, items, groupOf, ai: true });
  assert.deepEqual(typed.filter(row => row.type === 'question').map(row => row.id), ['函数2', '三角函数1'], '题号以输入开头的排前面');
  assert.match(typed.find(row => row.id === '函数2').hint, /已停用/);
  assert.deepEqual(typed.at(-1), { type: 'ai', key: 'ai', label: '问 AI：函数', hint: '在 AI 侧栏发送，附带当前页面上下文', id: '函数' });
  assert.deepEqual(paletteResults('今天', { pages, items, groupOf, ai: true }).filter(row => row.type === 'page').map(row => row.id), ['dashboard'], '按分组名也能找到页面');
  const keys = typed.map(row => row.key);
  assert.equal(new Set(keys).size, keys.length, '结果 key 不重复');
});
