/** 题库、练习与导出的统一题目筛选与日期语义。 */
import { itemsNow } from './data.js';
import { parseDay as parseReviewDate, daysBetween, businessToday } from '../core/date.js';
import { filterEntryDates } from './entry-date.js';
export const itemsOf = data => (Array.isArray(data?.items) ? data.items : []);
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
  if(filters.masteryMin!=null)result=result.filter(item=>asNumber(item.recall,0)>=filters.masteryMin);
  if(filters.masteryMax!=null)result=result.filter(item=>asNumber(item.recall,0)<=filters.masteryMax);
  if (filters.dueFilter) result = result.filter(item => matchesReviewTime(item, filters.dueFilter, filters.targetRecall));
  result = filterEntryDates(result, filters.entryDateRange, filters.sort);
  switch(filters.sort){
    case'none':break;
    case'entry-asc':
    case'entry-desc':break;
    case'mastery-desc':result.sort((a,b)=>asNumber(b.recall,0)-asNumber(a.recall,0));break;
    case'diff-desc':result.sort((a,b)=>asNumber(b.difficulty,0)-asNumber(a.difficulty,0));break;
    case'diff-asc':result.sort((a,b)=>asNumber(a.difficulty,0)-asNumber(b.difficulty,0));break;
    case'date-desc':result.sort((a,b)=>(b.last_review||'').localeCompare(a.last_review||''));break;
    case'due-asc':result.sort((a,b)=>(getDueDays(a)??999)-(getDueDays(b)??999));break;
    case'due-desc':result.sort((a,b)=>(getDueDays(b)??-999)-(getDueDays(a)??-999));break;
    case'created-asc':result.sort((a,b)=>compareCreation(a,b,'asc'));break;
    case'created-desc':result.sort((a,b)=>compareCreation(a,b,'desc'));break;
    default:result.sort((a,b)=>asNumber(a.recall,0)-asNumber(b.recall,0))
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
