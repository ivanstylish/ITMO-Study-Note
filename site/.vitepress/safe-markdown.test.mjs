import test from 'node:test';
import assert from 'node:assert/strict';
import MarkdownIt from 'markdown-it';
import { safeMarkdown } from './safe-markdown.mjs';

test('inline template examples remain literal in the reading site', () => {
  const md = new MarkdownIt();
  md.core.ruler.push('anchor', () => {});
  safeMarkdown(md, { files: [], pages: [], directories: [] });
  const html = md.render('tooltip 中的 `{{ ... }}` 原样保留。');
  assert.match(html, /<code>&#123;&#123; \.\.\. &#125;&#125;<\/code>/);
  assert.ok(!html.includes('{{'));
});

test('assessment links keep text, status symbols and their section target', () => {
  const md = new MarkdownIt();
  md.core.ruler.push('anchor', () => {});
  safeMarkdown(md, { files: [], pages: [], directories: [] });
  const html = md.render('[项目阶段 1/3　✓ ✗ ○](#assignments)\n\n✗ 未通过');
  assert.match(html, /href="#assignments"/);
  assert.match(html, /class="score-tiles"/);
  assert.match(html, /class="study-status failed">✗ 未通过/);
  assert.ok(!md.render('实验验收 1/2　✓ <img>').includes('score-tiles'));
});
