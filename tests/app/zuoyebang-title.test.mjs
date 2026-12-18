import { test } from 'node:test';
import assert from 'node:assert/strict';
import { compactImages, expandImages } from '../../assets/app/domain/zuoyebang-title.js';

const sample = '题干 $x=1$\n![示意图](https://example.test/a(b).png "标题)")\n![[本地图.png|320]]\n<img src="data:image/png;base64,AAAA" alt="a > b">\ndata:image/webp;base64,BBBB';

test('不同图片语法缩写且可逐字恢复原文', () => {
  const compact = compactImages(sample);
  assert.equal(compact.images.length, 4);
  assert.equal(compact.value, '题干 $x=1$\n[图片 1]\n[图片 2]\n[图片 3]\n[图片 4]');
  assert.equal(expandImages(compact.value, compact.images), sample);
});

test('编号避开原文中的同名占位文本，恢复只进行一次', () => {
  const text = '[图片 1] 是原文。![图](a.png "[图片 3]") ![[b.png]]';
  const compact = compactImages(text);
  assert.equal(compact.value, '[图片 1] 是原文。[图片 2] [图片 4]');
  assert.equal(expandImages(compact.value, compact.images), text);
});
