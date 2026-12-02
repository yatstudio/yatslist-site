#!/usr/bin/env node
// 把 data/i18n-cache/ja-ko/<dataset>.json 的日文 / 韩文译文回填为 *_ja / *_ko 字段（stats 工作流调用）。
// 薄包装：逻辑在 tools/apply_i18n.mjs（hash 匹配、空译文不覆盖、保持字段顺序与缩进）。
// 用法：node tools/apply_i18n_jako.mjs [--root DIR] [dataset ...]   （--root 默认仓库根目录，可指向临时副本）
import { main } from "./apply_i18n.mjs";

main(process.argv.slice(2), { groups: ["ja-ko"], label: "apply_i18n_jako" });
