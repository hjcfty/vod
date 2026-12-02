# -*- coding: utf-8 -*-
# 哔哩 · TVBox 源（11 合 1）
# 由 11 个「哔哩（XX）.py」合并：代码完全一致，此处只保留一份。
# 11 个大分类＝原 11 个源；每个大分类的子类型＝原源里的一级分类（即搜索关键词）。
# 合并目的：原本 11 个源同打 api.bilibili.com，一次搜索并发 11 请求 → 必被 412 风控；
#           合并后一次搜索只 1 个请求，另加 0.6s 节流 + 412/空响应容错。

#coding=utf-8
#!/usr/bin/python
import re
import sys
import json
import time
from datetime import datetime
from urllib.parse import quote, unquote

import requests

sys.path.append('..')

# ===== 分类（来自 bili_31_10vp.json，2026-11-02 替换；年代 time 筛选无接口对应，已去掉）=====
CATS_ORDER = ['演唱會', '演出现场', 'MV', '歌曲', '粤语歌曲', '老电影', '4k修复', '白噪音', '帕梅拉', '太極拳', '廣場舞', '健身', '舞蹈', '電影', '电影解说', '電視劇', '4K8K', '沙雕', '漫剧', '短剧', '模特', '小姐姐', '时尚', '潮流', '科技', '探索', '搞笑', 'AI', '人工智能', '宇宙', '路由器', '软件', '動物世界']
CATS = {'白噪音': ['白噪音4K', '窗白噪音4K', '环境白噪音4K', '自然白噪音4K', '助眠白噪音4K'], '帕梅拉': ['帕梅拉', '合集', 'Pamela Reif'], '太極拳': ['太極拳', '合集', '五連鞭'], '廣場舞': ['廣場舞'], '健身': ['健身', '瘦腿', '腹部', '手臂', '热身', '帕梅拉', '燃脂', '有氧', '拉伸'], '舞蹈': ['舞蹈', '宅舞', '街舞', '中国舞', '广场舞', '交谊舞', '舞蹈教程'], '電影': ['電影'], '电影解说': ['电影解说'], '電視劇': ['電視劇'], '4K8K': ['4K8K'], '沙雕': ['沙雕'], '漫剧': ['漫剧'], '短剧': ['短剧'], '模特': ['模特'], '小姐姐': ['小姐姐'], '时尚': ['时尚'], '潮流': ['潮流'], '科技': ['科技'], '探索': ['探索'], '搞笑': ['搞笑'], 'AI': ['AI'], '人工智能': ['人工智能'], '宇宙': ['宇宙'], '路由器': ['路由器'], '软件': ['软件'], '演唱會': ['演唱会', '邓紫棋', '鱼蛋', '何仟仟', '吴若希', '菊梓乔', '周杰伦', '陈奕迅', 'Beyond', '刘德华', '郭富城', '张学友', '黎明', '李宗盛', '邓丽君', '朴树', '林子祥', '任贤齐', '张信哲', '孙楠', '张宇', '周华健', '蔡依林', '薛之谦', '洛天依', '初音未来', '许嵩', '戴佩妮', '邓紫棋', '张韶涵', '蔡健雅', '莫文蔚', '刘若英', '周深', '毛不易', '汪苏泷', '李宇春', '徐佳莹', '杨宗纬', '胡彦斌', '杨千嬅', '张靓颖', '李荣浩', '杨丞琳', '林志炫', '陶喆', '胡夏', '李玉刚', '弦子', '陈小春', '萧亚轩', '鹿晗', '纵贯线', '许巍', '林俊杰', '赵雷', '谭咏麟', '凤凰传奇', '容祖儿', '周传雄', 'SHE', '苏打绿', '五月天', '张国荣', '梅艳芳', '孙燕姿', '李健', '华晨宇', '袁娅维', '大张伟', 'TFBOYS', '王俊凯', '易烊千玺', '王源', '田馥甄', '小虎队', '张杰', '王菲', '伍佰', '刀郎', '草蜢', '潘玮柏', '梁静茹', '林宥嘉', '蔡徐坤', '周慧敏', '李圣杰', '张惠妹', '萧敬腾', '周笔畅', '焦迈奇', '尤长靖', '郑中基', '谭维维', '陈慧娴', '张艺兴', '王嘉尔', '刘宪华', '张敬轩', '李克勤', '阿杜', '郭静', '崔健', '庾澄庆', '汪峰', '那英', '杨坤', '叶倩文', '王心凌', '张震岳', '韩红', '齐秦', '张雨生', '黄品源', '林忆莲', '丁当', '郑智化', '李玟', '谢霆锋', '黄小琥', '徐小凤', '任嘉伦', '卓依婷', '逃跑计划', '青鸟飞鱼', '飞儿乐队', '花儿乐队', '南拳妈妈', '水木年华', '动力火车', '筷子兄弟', '鹿先森乐队', '信乐队', '旅行团乐队', 'By2', '郁可唯', '宋亚森', '费玉清', '费翔', '金志文', '黄家强', '方大同', '吴克群', '罗大佑', '光良', '田震', '凤飞飞', '谭晶', '王杰', '羽泉', '金池', '屠洪刚', '戴荃', '郭采洁', '罗志祥', '王力宏', '林肯公园', '迈克尔杰克逊', '泰勒·斯威夫特', '阿黛尔', 'BIGBANG', 'LadyGaga', '贾斯丁比伯', '李贞贤', '酒井法子', '中岛美雪', '仓木麻衣', '后街男孩', '布兰妮', '夜愿乐队'], '動物世界': ['動物世界'], 'MV': ['MV'], '歌曲': ['歌曲'], '粤语歌曲': ['粤语歌曲'], '老电影': ['老电影'], '演出现场': ['演出现场'], '4k修复': ['4k修复']}
FILTERS = {'白噪音': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '白噪音4K'}, {'n': '窗白噪音', 'v': '窗白噪音4K'}, {'n': '环境白噪音', 'v': '环境白噪音4K'}, {'n': '自然白噪音', 'v': '自然白噪音4K'}, {'n': '助眠白噪音', 'v': '助眠白噪音4K'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '帕梅拉': [{'key': 'order', 'name': '排序', 'value': [{'n': '綜合排序', 'v': 'totalrank'}, {'n': '最多點擊', 'v': 'click'}, {'n': '最新發布', 'v': 'pubdate'}, {'n': '最多彈幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '時長', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分鐘以上', 'v': '4'}, {'n': '30~60分鐘', 'v': '3'}, {'n': '10~30分鐘', 'v': '2'}, {'n': '10分鐘以下', 'v': '1'}]}, {'key': 'tid', 'name': '分類', 'value': [{'n': '全部', 'v': ''}, {'n': '合集', 'v': '合集'}, {'n': 'Pamela Reif', 'v': 'Pamela Reif'}]}], '太極拳': [{'key': 'order', 'name': '排序', 'value': [{'n': '綜合排序', 'v': 'totalrank'}, {'n': '最多點擊', 'v': 'click'}, {'n': '最新發布', 'v': 'pubdate'}, {'n': '最多彈幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '時長', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分鐘以上', 'v': '4'}, {'n': '30~60分鐘', 'v': '3'}, {'n': '10~30分鐘', 'v': '2'}, {'n': '10分鐘以下', 'v': '1'}]}, {'key': 'tid', 'name': '分類', 'value': [{'n': '全部', 'v': ''}, {'n': '合集', 'v': '合集'}, {'n': '五連鞭', 'v': '五連鞭'}]}], '廣場舞': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '健身': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '健身'}, {'n': '瘦腿', 'v': '瘦腿'}, {'n': '腹部', 'v': '腹部'}, {'n': '手臂', 'v': '手臂'}, {'n': '热身', 'v': '热身'}, {'n': '帕梅拉', 'v': '帕梅拉'}, {'n': '燃脂', 'v': '燃脂'}, {'n': '有氧', 'v': '有氧'}, {'n': '拉伸', 'v': '拉伸'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '舞蹈': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '舞蹈'}, {'n': '宅舞', 'v': '宅舞'}, {'n': '街舞', 'v': '街舞'}, {'n': '中国舞', 'v': '中国舞'}, {'n': '广场舞', 'v': '广场舞'}, {'n': '交谊舞', 'v': '交谊舞'}, {'n': '教程', 'v': '舞蹈教程'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '電影': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '电影解说': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '電視劇': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '4K8K': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '沙雕': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '漫剧': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '短剧': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '模特': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '小姐姐': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '时尚': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '潮流': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '科技': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '探索': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '搞笑': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], 'AI': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '人工智能': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '宇宙': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '路由器': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '软件': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '演唱會': [{'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '演唱会'}, {'n': '邓紫棋', 'v': '邓紫棋'}, {'n': '鱼蛋', 'v': '鱼蛋'}, {'n': '何仟仟', 'v': '何仟仟'}, {'n': '吴若希', 'v': '吴若希'}, {'n': '菊梓乔', 'v': '菊梓乔'}, {'n': '周杰伦', 'v': '周杰伦'}, {'n': '陈奕迅', 'v': '陈奕迅'}, {'n': 'Beyond', 'v': 'Beyond'}, {'n': '刘德华', 'v': '刘德华'}, {'n': '郭富城', 'v': '郭富城'}, {'n': '张学友', 'v': '张学友'}, {'n': '黎明', 'v': '黎明'}, {'n': '李宗盛', 'v': '李宗盛'}, {'n': '邓丽君', 'v': '邓丽君'}, {'n': '朴树', 'v': '朴树'}, {'n': '林子祥', 'v': '林子祥'}, {'n': '任贤齐', 'v': '任贤齐'}, {'n': '张信哲', 'v': '张信哲'}, {'n': '孙楠', 'v': '孙楠'}, {'n': '张宇', 'v': '张宇'}, {'n': '周华健', 'v': '周华健'}, {'n': '蔡依林', 'v': '蔡依林'}, {'n': '薛之谦', 'v': '薛之谦'}, {'n': '洛天依', 'v': '洛天依'}, {'n': '初音未来', 'v': '初音未来'}, {'n': '许嵩', 'v': '许嵩'}, {'n': '戴佩妮', 'v': '戴佩妮'}, {'n': '邓紫棋', 'v': '邓紫棋'}, {'n': '张韶涵', 'v': '张韶涵'}, {'n': '蔡健雅', 'v': '蔡健雅'}, {'n': '莫文蔚', 'v': '莫文蔚'}, {'n': '刘若英', 'v': '刘若英'}, {'n': '周深', 'v': '周深'}, {'n': '毛不易', 'v': '毛不易'}, {'n': '汪苏泷', 'v': '汪苏泷'}, {'n': '李宇春', 'v': '李宇春'}, {'n': '徐佳莹', 'v': '徐佳莹'}, {'n': '杨宗纬', 'v': '杨宗纬'}, {'n': '胡彦斌', 'v': '胡彦斌'}, {'n': '杨千嬅', 'v': '杨千嬅'}, {'n': '张靓颖', 'v': '张靓颖'}, {'n': '李荣浩', 'v': '李荣浩'}, {'n': '杨丞琳', 'v': '杨丞琳'}, {'n': '林志炫', 'v': '林志炫'}, {'n': '陶喆', 'v': '陶喆'}, {'n': '胡夏', 'v': '胡夏'}, {'n': '李玉刚', 'v': '李玉刚'}, {'n': '弦子', 'v': '弦子'}, {'n': '陈小春', 'v': '陈小春'}, {'n': '萧亚轩', 'v': '萧亚轩'}, {'n': '鹿晗', 'v': '鹿晗'}, {'n': '纵贯线', 'v': '纵贯线'}, {'n': '许巍', 'v': '许巍'}, {'n': '林俊杰', 'v': '林俊杰'}, {'n': '赵雷', 'v': '赵雷'}, {'n': '谭咏麟', 'v': '谭咏麟'}, {'n': '凤凰传奇', 'v': '凤凰传奇'}, {'n': '容祖儿', 'v': '容祖儿'}, {'n': '周传雄', 'v': '周传雄'}, {'n': 'SHE', 'v': 'SHE'}, {'n': '苏打绿', 'v': '苏打绿'}, {'n': '五月天', 'v': '五月天'}, {'n': '张国荣', 'v': '张国荣'}, {'n': '梅艳芳', 'v': '梅艳芳'}, {'n': '孙燕姿', 'v': '孙燕姿'}, {'n': '李健', 'v': '李健'}, {'n': '华晨宇', 'v': '华晨宇'}, {'n': '袁娅维', 'v': '袁娅维'}, {'n': '大张伟', 'v': '大张伟'}, {'n': 'TFBOYS', 'v': 'TFBOYS'}, {'n': '王俊凯', 'v': '王俊凯'}, {'n': '易烊千玺', 'v': '易烊千玺'}, {'n': '王源', 'v': '王源'}, {'n': '田馥甄', 'v': '田馥甄'}, {'n': '小虎队', 'v': '小虎队'}, {'n': '张杰', 'v': '张杰'}, {'n': '王菲', 'v': '王菲'}, {'n': '伍佰', 'v': '伍佰'}, {'n': '刀郎', 'v': '刀郎'}, {'n': '草蜢', 'v': '草蜢'}, {'n': '潘玮柏', 'v': '潘玮柏'}, {'n': '梁静茹', 'v': '梁静茹'}, {'n': '林宥嘉', 'v': '林宥嘉'}, {'n': '蔡徐坤', 'v': '蔡徐坤'}, {'n': '周慧敏', 'v': '周慧敏'}, {'n': '李圣杰', 'v': '李圣杰'}, {'n': '张惠妹', 'v': '张惠妹'}, {'n': '萧敬腾', 'v': '萧敬腾'}, {'n': '周笔畅', 'v': '周笔畅'}, {'n': '焦迈奇', 'v': '焦迈奇'}, {'n': '尤长靖', 'v': '尤长靖'}, {'n': '郑中基', 'v': '郑中基'}, {'n': '谭维维', 'v': '谭维维'}, {'n': '陈慧娴', 'v': '陈慧娴'}, {'n': '张艺兴', 'v': '张艺兴'}, {'n': '王嘉尔', 'v': '王嘉尔'}, {'n': '刘宪华', 'v': '刘宪华'}, {'n': '张敬轩', 'v': '张敬轩'}, {'n': '李克勤', 'v': '李克勤'}, {'n': '阿杜', 'v': '阿杜'}, {'n': '郭静', 'v': '郭静'}, {'n': '崔健', 'v': '崔健'}, {'n': '庾澄庆', 'v': '庾澄庆'}, {'n': '汪峰', 'v': '汪峰'}, {'n': '那英', 'v': '那英'}, {'n': '杨坤', 'v': '杨坤'}, {'n': '叶倩文', 'v': '叶倩文'}, {'n': '王心凌', 'v': '王心凌'}, {'n': '张震岳', 'v': '张震岳'}, {'n': '韩红', 'v': '韩红'}, {'n': '齐秦', 'v': '齐秦'}, {'n': '张雨生', 'v': '张雨生'}, {'n': '黄品源', 'v': '黄品源'}, {'n': '林忆莲', 'v': '林忆莲'}, {'n': '丁当', 'v': '丁当'}, {'n': '郑智化', 'v': '郑智化'}, {'n': '李玟', 'v': '李玟'}, {'n': '谢霆锋', 'v': '谢霆锋'}, {'n': '黄小琥', 'v': '黄小琥'}, {'n': '徐小凤', 'v': '徐小凤'}, {'n': '任嘉伦', 'v': '任嘉伦'}, {'n': '卓依婷', 'v': '卓依婷'}, {'n': '逃跑计划', 'v': '逃跑计划'}, {'n': '青鸟飞鱼', 'v': '青鸟飞鱼'}, {'n': '飞儿乐队', 'v': '飞儿乐队'}, {'n': '花儿乐队', 'v': '花儿乐队'}, {'n': '南拳妈妈', 'v': '南拳妈妈'}, {'n': '水木年华', 'v': '水木年华'}, {'n': '动力火车', 'v': '动力火车'}, {'n': '筷子兄弟', 'v': '筷子兄弟'}, {'n': '鹿先森乐队', 'v': '鹿先森乐队'}, {'n': '信乐队', 'v': '信乐队'}, {'n': '旅行团乐队', 'v': '旅行团乐队'}, {'n': 'By2', 'v': 'By2'}, {'n': '郁可唯', 'v': '郁可唯'}, {'n': '宋亚森', 'v': '宋亚森'}, {'n': '费玉清', 'v': '费玉清'}, {'n': '费翔', 'v': '费翔'}, {'n': '金志文', 'v': '金志文'}, {'n': '黄家强', 'v': '黄家强'}, {'n': '方大同', 'v': '方大同'}, {'n': '吴克群', 'v': '吴克群'}, {'n': '罗大佑', 'v': '罗大佑'}, {'n': '光良', 'v': '光良'}, {'n': '田震', 'v': '田震'}, {'n': '凤飞飞', 'v': '凤飞飞'}, {'n': '谭晶', 'v': '谭晶'}, {'n': '王杰', 'v': '王杰'}, {'n': '羽泉', 'v': '羽泉'}, {'n': '金池', 'v': '金池'}, {'n': '屠洪刚', 'v': '屠洪刚'}, {'n': '戴荃', 'v': '戴荃'}, {'n': '郭采洁', 'v': '郭采洁'}, {'n': '罗志祥', 'v': '罗志祥'}, {'n': '王力宏', 'v': '王力宏'}, {'n': '林肯公园', 'v': '林肯公园'}, {'n': '迈克尔杰克逊', 'v': '迈克尔杰克逊'}, {'n': '泰勒·斯威夫特', 'v': '泰勒·斯威夫特'}, {'n': '阿黛尔', 'v': '阿黛尔'}, {'n': 'BIGBANG', 'v': 'BIGBANG'}, {'n': 'LadyGaga', 'v': 'LadyGaga'}, {'n': '贾斯丁比伯', 'v': '贾斯丁比伯'}, {'n': '李贞贤', 'v': '李贞贤'}, {'n': '酒井法子', 'v': '酒井法子'}, {'n': '中岛美雪', 'v': '中岛美雪'}, {'n': '仓木麻衣', 'v': '仓木麻衣'}, {'n': '后街男孩', 'v': '后街男孩'}, {'n': '布兰妮', 'v': '布兰妮'}, {'n': '夜愿乐队', 'v': '夜愿乐队'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '動物世界': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], 'MV': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '歌曲': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '粤语歌曲': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '老电影': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '演出现场': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '4k修复': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}]}
_LAST = [0.0]      # 上次 B站请求时刻（模块级，节流用）


from base.spider import Spider

class Spider(Spider):
    def getName(self):
        return "B站视频"

    def init(self, extend):
        try:
            self.extendDict = json.loads(extend)
        except:
            self.extendDict = {}
        
        self.header = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/94.0.4606.54 Safari/537.36",
            "Referer": "https://www.bilibili.com",
        }

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def homeContent(self, filter=None):
        classes = [{'type_id': n, 'type_name': n} for n in CATS_ORDER]
        filters = {}
        for n in CATS_ORDER:
            filters[n] = FILTERS.get(n, [])
        return {'class': classes, 'filters': filters, 'list': []}

    def homeVideoContent(self):
        result = {}
        url = 'https://api.bilibili.com/x/web-interface/index/top/feed/rcmd?y_num=1&fresh_type=3&feed_version=SEO_VIDEO&fresh_idx_1h=1&fetch_row=1&fresh_idx=1&brush=0&homepage_ver=1&ps=20'
        r = requests.get(url, headers=self.header, timeout=5)
        data = json.loads(self.cleanText(r.text))
        try:
            result['list'] = []
            vodList = data['data']['item']
            for vod in vodList:
                aid = str(vod['id']).strip()
                title = self.removeHtmlTags(vod['title']).strip()
                img = vod['pic'].strip()
                remark = time.strftime('%H:%M:%S', time.gmtime(vod['duration']))
                if remark.startswith('00:'):
                    remark = remark[3:]
                if remark == '00:00':
                    continue
                result['list'].append({
                    'vod_id': aid,
                    'vod_name': title,
                    'vod_pic': img,
                    'vod_remarks': remark
                })
        except:
            pass
        return result

    def categoryContent(self, cid, page, filter, ext):
        """大类 cid + 子类型（tid/kw 关键词）+ 排序 order + 时长 duration；未选则落回该大类第一个关键词"""
        try:
            page = int(page)
        except Exception:
            page = 1
        cid = str(cid or '')
        kws = CATS.get(cid) or []
        kw = ''
        order = ''
        duration = ''
        if isinstance(ext, dict):
            kw = str(ext.get('tid') or ext.get('kw') or '').strip()
            order = str(ext.get('order') or '').strip()
            duration = str(ext.get('duration') or '').strip()
        if isinstance(filter, dict):
            if not kw:
                kw = str(filter.get('tid') or filter.get('kw') or '').strip()
            if not order:
                order = str(filter.get('order') or '').strip()
            if not duration:
                duration = str(filter.get('duration') or '').strip()
        if not kw:
            kw = kws[0] if kws else cid
        return self._search(kw, page, order, duration)

    def detailContent(self, did):
        aid = did[0]
        if aid.startswith('UP主&&&'):
            bizId = aid[6:]
            oid = ''
            url = f'https://api.bilibili.com/x/v2/medialist/resource/list?mobi_app=web&type=1&oid={oid}&biz_id={bizId}&otype=1&ps=100&direction=false&desc=true&sort_field=1&tid=0&with_current=false'
            r = self.fetch(url, headers=self.header, timeout=5)
            videoList = r.json()['data']['media_list']
            vod = {
                "vod_id": aid,
                "vod_name": '播放列表',
                'vod_play_from': 'B站视频'
            }
            playUrl = ''
            for video in videoList:
                remark = time.strftime('%H:%M:%S', time.gmtime(video['duration']))
                name = self.removeHtmlTags(video['title']).strip().replace("#", "-").replace('$', '*')
                if remark.startswith('00:'):
                    remark = remark[3:]
                playUrl += f"[{remark}]/{name}$bvid&&&{video['bv_id']}#"
            vod['vod_play_url'] = playUrl.strip('#')
            result = {'list': [vod]}
            return result
        url = f"https://api.bilibili.com/x/web-interface/view?aid={aid}"
        r = self.fetch(url, headers=self.header, timeout=10)
        data = json.loads(self.cleanText(r.text))
        if "staff" in data['data']:
            director = ''
            for staff in data['data']['staff']:
                director += '[a=cr:{{"id":"UP主&&&{}","name":"{}"}}/]{}[/a],'.format(staff['mid'], staff['name'], staff['name'])
        else:
            director = '[a=cr:{{"id":"UP主&&&{}","name":"{}"}}/]{}[/a]'.format(data['data']['owner']['mid'], data['data']['owner']['name'], data['data']['owner']['name'])
        vod = {
            "vod_id": aid,
            "vod_name": self.removeHtmlTags(data['data']['title']),
            "vod_pic": data['data']['pic'],
            "type_name": data['data']['tname'],
            "vod_year": datetime.fromtimestamp(data['data']['pubdate']).strftime('%Y-%m-%d %H:%M:%S'),
            "vod_content": data['data']['desc'].replace('\xa0', ' ').replace('\n\n', '\n').strip(),
            "vod_director": director
        }
        videoList = data['data']['pages']
        playUrl = ''
        for video in videoList:
            remark = time.strftime('%H:%M:%S', time.gmtime(video['duration']))
            name = self.removeHtmlTags(video['part']).strip().replace("#", "-").replace('$', '*')
            if remark.startswith('00:'):
                remark = remark[3:]
            playUrl = playUrl + f"[{remark}]/{name}${aid}_{video['cid']}#"
        url = f'https://api.bilibili.com/x/web-interface/archive/related?aid={aid}'
        r = self.fetch(url, headers=self.header, timeout=5)
        data = json.loads(self.cleanText(r.text))
        videoList = data['data']
        playUrl = playUrl.strip('#') + '$$$'
        for video in videoList:
            remark = time.strftime('%H:%M:%S', time.gmtime(video['duration']))
            if remark.startswith('00:'):
                remark = remark[3:]
            name = self.removeHtmlTags(video['title']).strip().replace("#", "-").replace('$', '*')
            playUrl = playUrl + '[{}]/{}${}_{}#'.format(remark, name, video['aid'], video['cid'])
        vod['vod_play_from'] = 'B站视频$$$相关视频'
        vod['vod_play_url'] = playUrl.strip('#')
        result = {
            'list': [
                vod
            ]
        }
        return result

    def searchContent(self, key, quick, pg=1):
        if quick:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 0, 'total': 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        return self._search(key, page)

    def _throttle(self):
        """同实例两次 B站请求至少间隔 0.6s，降低被风控概率"""
        now = time.time()
        gap = now - _LAST[0]
        if gap < 0.6:
            time.sleep(0.6 - gap)
        _LAST[0] = time.time()

    def _search(self, kw, page, order='', duration=''):
        """搜索/分类统一出口：412、空响应、非 JSON 一律返回空列表，绝不抛异常；
        order/duration 对应 B站搜索参数（0/空 = 默认，省略不传）"""
        result = {'list': [], 'page': page, 'pagecount': 1, 'limit': 0, 'total': 0}
        try:
            self._throttle()
            url = ('https://api.bilibili.com/x/web-interface/wbi/search/type'
                   '?search_type=video&keyword={}&page={}').format(quote(str(kw)), page)
            if order and order != '0':
                url += '&order=' + quote(str(order))
            if duration and duration != '0':
                url += '&duration=' + quote(str(duration))
            r = self.fetch(url, headers=self.header, timeout=10)
            txt = self.cleanText(r.text or '')
            jo = json.loads(txt) if txt.strip() else {}
        except Exception as e:
            print('[bili] search kw={} page={} err={}'.format(kw, page, repr(e)))
            return result
        data = jo.get('data') or {}
        if jo.get('code') != 0 or 'result' not in data:
            tag = '风控(v_voucher)' if 'v_voucher' in data else '无结果'
            print('[bili] search kw={} page={} {} code={} msg={}'.format(
                kw, page, tag, jo.get('code'), jo.get('message')))
            return result
        videos = []
        for vod in (data.get('result') or []):
            if vod.get('type') != 'video':
                continue
            aid = str(vod.get('aid', '')).strip()
            if not aid:
                continue
            title = self.removeHtmlTags(self.cleanText(str(vod.get('title', ''))))
            pic = str(vod.get('pic', '') or '').strip()
            img = 'https:' + pic if pic else ''
            videos.append({'vod_id': aid, 'vod_name': title,
                           'vod_pic': img,
                           'vod_remarks': self._fmtDur(str(vod.get('duration', '') or ''))})
        numPages = data.get('numPages') or 1
        result['list'] = videos
        result['pagecount'] = int(numPages)
        result['limit'] = len(videos)
        result['total'] = data.get('numResults') or len(videos)
        return result

    def _fmtDur(self, s):
        """时长格式化：兼容 MM:SS / H:MM:SS / 纯秒数"""
        s = str(s or '').strip()
        if not s:
            return ''
        if ':' not in s:
            if not s.isdigit():
                return ''
            sec = int(s)
            h, m, r = sec // 3600, (sec % 3600) // 60, sec % 60
            if h:
                return '{:02d}:{:02d}:{:02d}'.format(h, m, r)
            return '{:02d}:{:02d}'.format(m, r)
        nums = []
        for p in s.split(':'):
            p = p.strip()
            nums.append(int(p) if p.isdigit() else 0)
        if len(nums) >= 3:
            return '{:02d}:{:02d}:{:02d}'.format(nums[0], nums[1], nums[2])
        if len(nums) == 2:
            m, r = nums[0], nums[1]
            if m >= 60:
                return '{:02d}:{:02d}:{:02d}'.format(m // 60, m % 60, r)
            return '{:02d}:{:02d}'.format(m, r)
        return ''

    def playUrlJson(self, aid, cid, qn):
        """请求 playurl（fnval=1 → durl 直链形态；B站现返回单段 mp4），失败返回 {}"""
        url = ('https://api.bilibili.com/x/player/playurl?avid={}&cid={}&qn={}'
               '&fnval=1&fnver=0&fourk=1&_={}').format(aid, cid, qn, int(time.time() * 1000))
        try:
            r = self.fetch(url, headers=self.header, timeout=8)
            return json.loads(self.cleanText(r.text))
        except:
            return {}

    def playerContent(self, flag, pid, vipFlags):
        result = {}

        # 1. 解析aid和cid
        if pid.startswith('bvid&&&'):
            url = "https://api.bilibili.com/x/web-interface/view?bvid={}".format(pid[7:])
            r = self.fetch(url, headers=self.header, timeout=10)
            data = r.json()['data']
            aid = data['aid']
            cid = data['cid']
        else:
            idList = pid.split("_")
            aid = idList[0]
            cid = idList[1]

        # 2. 照一键的方法：720p优先，逐档取单条直链（64=720p → 32=480p → 16=360p），
        #    取到即停，不再返回多清晰度列表（多清晰度时壳默认的那档容易偏低）。
        #    直链带 deadline 时效，一律实时解析、不缓存。
        url = ""
        for qn in (64, 32, 16):
            jd = self.playUrlJson(aid, cid, qn)
            durl = ((jd.get('data') or {}).get('durl')) or []
            if durl and durl[0].get('url'):
                url = durl[0]['url']
                break

        if not url:
            print('[bili] 未取到直链 aid={} cid={}'.format(aid, cid))
            return result

        result["parse"] = 0
        result["url"] = url
        result["header"] = self.header
        result['danmaku'] = 'https://api.bilibili.com/x/v1/dm/list.so?oid={}'.format(cid)
        return result

    def destroy(self):
        pass

    def removeHtmlTags(self, src):
        from re import sub, compile
        clean = compile('<.*?>')
        return sub(clean, '', src)
