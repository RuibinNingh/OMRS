/** 初次布局不占用主线程。只接收节点身份和边。 */
import { layout } from './graph-layout.js';

self.onmessage = ({ data }) => {
  const start = performance.now();
  const result = layout(data.problems, data.questions, data.links);
  self.postMessage({ result, duration: performance.now() - start });
};
