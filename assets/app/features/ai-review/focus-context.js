/** 待审核请求涉及的题干：每次打开都重新读取，不用题库页留下的旧内容。 */
import { dropDetail, ensureDetail } from '../../domain/question/index.js';
import { itemsNow } from '../../domain/data.js';
import { questionTargets, targetKey } from './focus-spec.js';

const LIMIT = 60;
export async function loadQuestions(item, { alive, paint, into }) {
  const rows = questionTargets(item).slice(0, LIMIT);
  for (let i = 0; i < rows.length && alive(); i += 6) {
    await Promise.all(rows.slice(i, i + 6).map(async row => {
      const uid = row.uid || itemsNow().find(known => known.question_id === row.question_id)?.uid || row.question_id;
      dropDetail(uid);
      const detail = await ensureDetail(uid, row.question_id);
      if (detail && alive()) into.set(targetKey(row), detail);
    }));
    if (alive()) paint();
  }
}
