/** 手机（≤760px）结果页在「原卷」与「识别结果」之间切换；桌面两栏并排，不受影响。 */
export function createResponsiveUI(host, state, repaint) {
  let page = 'review';
  const isPhone = () => matchMedia('(max-width: 760px)').matches;
  const top = () => host.closest('#panel-zuoyebang')?.scrollTo({ top: 0, behavior: 'smooth' });
  return {
    page: () => page,
    paint(workspace) {
      workspace.classList.toggle('is-mobile-source', page === 'source');
      workspace.classList.toggle('is-mobile-review', page !== 'source');
    },
    toReview() { page = 'review'; },
    /** 重拍或零定位自动画框时，手机直接显示原卷。 */
    toSource() { if (isPhone()) page = 'source'; },
    /** 手机原卷里点题框：切到该题的识别结果。 */
    reviewFromPaper() { if (isPhone() && page === 'source') { page = 'review'; top(); } },
    show(next) {
      if ((!state.search && !state.render) || !isPhone() || !['source', 'review'].includes(next) || next === page) return;
      page = next; repaint(); top();
    },
  };
}
