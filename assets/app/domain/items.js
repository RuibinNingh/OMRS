/** 题库、练习与导出的统一题目筛选与日期语义。 */
import { itemsNow } from './data.js';
import { parseDay as parseReviewDate, daysBetween, businessToday } from '../core/date.js';
import { filterEntryDates } from './entry-date.js';
export const itemsOf = data => (Array.isArray(data?.items) ? data.items : []);
export const VALUE_ORDER_HINT = '先需复习，再新题，最后提前巩固；数值只在同池内比较';
export const VALUE_POOL_LABELS = Object.freeze({ review: '需复习', new: '新题', early: '提前巩固' });
export function masteryOf(item) {
  if (item?.mastery_semantics !== 'answer-v1') return null;
  const value = item?.mastery;
  return value != null && value !== '' && Number.isFinite(Number(value)) ? Number(value) : null;
}
export function masteryLevel(item) {
  const value = masteryOf(item);
  return value == null ? 'new' : value < 0.4 ? 'low' : value < 0.8 ? 'mid' : 'high';
}
export const isLowMastery = item => !item?.suspended && !item?.archived && masteryOf(item) != null && masteryOf(item) < 0.4;
/** 价值只在池内比较；调用方对展示副本排序，不重排计划数据。 */
export function compareValue(a, b) {
  const pools = { review: 0, new: 1, early: 2 };
  const ap = pools[a?.value_pool] ?? 3, bp = pools[b?.value_pool] ?? 3;
  return ap - bp || (a?.value_rank ?? Infinity) - (b?.value_rank ?? Infinity)
    || String(a?.question_id || a?.uid || '').localeCompare(String(b?.question_id || b?.uid || ''));
}
const compareMastery = (a, b, descending = false) => {
  const av = masteryOf(a), bv = masteryOf(b);
  if (av == null || bv == null) return av == null && bv == null ? 0 : av == null ? (descending ? 1 : -1) : (descending ? -1 : 1);
  return descending ? bv - av : av - bv;
};
function asNumber(value,fallback=0){const n=Number(value);return Number.isFinite(n)?n:fallback}
function getItems(){return [...itemsNow()]}
function getItemByUid(uid){return getItems().find(item=>item.uid===uid)||null}
const getDueDays = item => dueDays(item);
export function reviewNeeded(item, target) {
  return item?.recall != null && (target == null ? (getDueDays(item) ?? 1) <= 0 : item.recall < target);
}

function matchesReviewTime(item, value, target) {
  if (value === 'new') return item.recall === null;
  if (value === 'due') return reviewNeeded(item, target);
  const days = getDueDays(item);
  if (days == null) return false;
  if (value === 'overdue') return days < 0;
  if (value === 'today') return days === 0;
  if (value === '3days') return days > 0 && days <= 3;
  if (value === '7days') return days > 0 && days <= 7;
  if (value === 'after') return days > 7;
  return value !== 'future' || days > 0;
}

function parseCreationDate(value) {
  const text = String(value || '').trim();
  if (!text) return null;
  const date = text.length <= 10 ? parseReviewDate(text) : new Date(text);
  return date && !Number.isNaN(date.getTime()) ? date : null;
}
export function creationDateValue(item) {
  const precise = parseCreationDate(item?.created_at);
  if (precise) return precise.getTime();
  const entry = parseCreationDate(item?.entry_date);
  return entry ? entry.getTime() : null;
}
function compareCreation(a, b, direction) {
  const av = creationDateValue(a), bv = creationDateValue(b);
  if (av == null && bv == null) return String(a?.uid || '').localeCompare(String(b?.uid || ''), 'zh-CN');
  if (av == null) return 1;
  if (bv == null) return -1;
  if (av !== bv) return direction === 'desc' ? bv - av : av - bv;
  return String(a?.uid || '').localeCompare(String(b?.uid || ''), 'zh-CN');
}
export function filterItems(items,filters){
  let result=[...items];
  if(filters.suspended!=='all'&&filters.suspended!=='suspended')result=result.filter(item=>!item.suspended);
  else if(filters.suspended==='suspended')result=result.filter(item=>item.suspended);
  if(filters.text){result=result.filter(item=>[item.uid,item.subject,item.category,item.tag,...(item.knowledge_tags||[]),...(item.labels||[])].join(' ').toLowerCase().includes(filters.text))}
  if(filters.subject)result=result.filter(item=>item.subject===filters.subject);
  if(filters.category)result=result.filter(item=>item.category===filters.category);
  if(filters.tag)result=result.filter(item=>(item.tag||'').includes(filters.tag));
  if(filters.knowledgeTag)result=result.filter(item=>(item.knowledge_tags||[]).includes(filters.knowledgeTag));
  if(filters.labels?.length){result=result.filter(item=>{const values=new Set(item.labels||[]);return filters.labelMode==='all'?filters.labels.every(label=>values.has(label)):filters.labels.some(label=>values.has(label))})}
  result=result.filter(item=>asNumber(item.difficulty,0)>=(filters.difficultyMin??0)&&asNumber(item.difficulty,0)<=(filters.difficultyMax??10));
  if(filters.masteryMin!=null)result=result.filter(item=>masteryOf(item)!=null&&masteryOf(item)>=filters.masteryMin);
  if(filters.masteryMax!=null)result=result.filter(item=>masteryOf(item)!=null&&masteryOf(item)<=filters.masteryMax);
  if(filters.lowMastery)result=result.filter(isLowMastery);
  if (filters.dueFilter) result = result.filter(item => matchesReviewTime(item, filters.dueFilter, filters.targetRecall));
  result = filterEntryDates(result, filters.entryDateRange, filters.sort);
  switch(filters.sort){
    case'none':break;
    case'entry-asc':
    case'entry-desc':break;
    case'mastery-desc':result.sort((a,b)=>compareMastery(a,b,true));break;
    case'value-desc':result.sort(compareValue);break;
    case'recall-asc':result.sort((a,b)=>(a.recall??-1)-(b.recall??-1));break;
    case'recall-desc':result.sort((a,b)=>(b.recall??-1)-(a.recall??-1));break;
    case'diff-desc':result.sort((a,b)=>asNumber(b.difficulty,0)-asNumber(a.difficulty,0));break;
    case'diff-asc':result.sort((a,b)=>asNumber(a.difficulty,0)-asNumber(b.difficulty,0));break;
    case'date-desc':result.sort((a,b)=>(b.last_review||'').localeCompare(a.last_review||''));break;
    case'due-asc':result.sort((a,b)=>(getDueDays(a)??999)-(getDueDays(b)??999));break;
    case'due-desc':result.sort((a,b)=>(getDueDays(b)??-999)-(getDueDays(a)??-999));break;
    case'created-asc':result.sort((a,b)=>compareCreation(a,b,'asc'));break;
    case'created-desc':result.sort((a,b)=>compareCreation(a,b,'desc'));break;
    default:result.sort(compareMastery)
  }
  return result
}


export const allItems = getItems;
export const itemOf = uid => getItemByUid(String(uid || '')) || {};
export const filterAll = filterItems;
export { parseReviewDate };
/** 距到期天数（负数=逾期）。today 只认 Date：被当作 map / filter 回调时第二个参数是下标，一律退回今天。 */
export function dueDays(item, today) {
  const due = parseReviewDate(item?.next_review_date ?? item?.due_date);
  if (!due) return item?.is_revived ? 0 : null;
  if (!(today instanceof Date) || Number.isNaN(today.getTime())) today = businessToday();
  return daysBetween(today, due);
}
export function practiceFilters({subject='',category='',ktag='',labels=[],labelMode='any'}={}){
  return {text:'',subject,category,tag:'',knowledgeTag:ktag,labels:[...labels],labelMode,difficultyMin:0,difficultyMax:10,masteryMin:null,masteryMax:null,dueFilter:'',suspended:'',sort:'none'};
}
export const filterPractice = (items,filters) => filterItems(Array.isArray(items)?items:[],practiceFilters(filters));
const zh = (a, b) => a.localeCompare(b, 'zh-CN');
const uniq = values => [...new Set(values.filter(Boolean))].sort(zh);

export function facets(items) {
  const list = Array.isArray(items) ? items : [];
  return {
    subjects: uniq(list.map(item => item.subject)),
    categories: uniq(list.map(item => item.category)),
    ktags: uniq(list.flatMap(item => item.knowledge_tags || [])),
  };
}
