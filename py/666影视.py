# -*- coding: utf-8 -*-
"""
6v666影视 Python Spider — 兼容 FongMi/TV (T3) 与 WebHomeTV / PeekPro (T4)
站点: https://6v666.com/dy/   (帝国CMS + dygang/ecms106 模板)

特性:
  - 纯HTML通道: 站点无苹果CMS API, 全量网页解析
  - 分类体系: 电影(含子类) / 电视剧 / 动漫 / 短剧 / 综艺
  - 静态分页: /dy/bangumi/index_2.html 风格, 兼容首页 /dy/index_2.html
  - 详情页: 帝国CMS特有 ◎字段 格式解析(片名/年代/产地/导演/主演/简介)
  - 播放源: 磁力链接 + 迅雷/夸克/百度云盘, 多线路聚合
  - 搜索: POST /e/search/index.php (帝国CMS标准搜索) + GET 降级方案
  - 反反爬: 全链路 Referer, 短超时, SSL 禁验证
"""

import sys
import re
import time

sys.path.append('..')

# ===== 兼容导入 =====
try:
    from base.spider import Spider
except ImportError:
    import requests as _rq
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass

    class Spider:
        def fetch(self, url, headers=None, data=None, **kw):
            timeout = kw.pop('timeout', 15)
            method = kw.pop('method', 'POST' if data else 'GET')
            if method == 'POST':
                r = _rq.post(url, headers=headers, data=data, timeout=timeout, verify=False, **kw)
            else:
                r = _rq.get(url, headers=headers, timeout=timeout, verify=False, **kw)
            r.encoding = 'utf-8'
            return r

from urllib.parse import quote, urlencode


# ============================================================
# 常量
# ============================================================

HOST = "https://6v666.com"
BASE = HOST + "/dy"
UA = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
SITE_NAME = "6v666影视"

# 分类: 一级分类 + 电影子分类
# type_slug 为静态路径(相对 HOST), 分页规则: slug + "index_{pg}.html"
CLASSES = [
    {"type_name": "电影", "type_id": "1", "type_slug": "/dy/"},
    {"type_name": "动作片", "type_id": "2", "type_slug": "/dy/bangumi/"},
    {"type_name": "喜剧片", "type_id": "3", "type_slug": "/dy/tvplay/"},
    {"type_name": "爱情片", "type_id": "4", "type_slug": "/dy/aqp/"},
    {"type_name": "科幻片", "type_id": "5", "type_slug": "/dy/khp/"},
    {"type_name": "剧情片", "type_id": "6", "type_slug": "/dy/jqp/"},
    {"type_name": "恐怖片", "type_id": "7", "type_slug": "/dy/kbp/"},
    {"type_name": "战争片", "type_id": "17", "type_slug": "/dy/zzp/"},
    {"type_name": "纪录片", "type_id": "18", "type_slug": "/dy/jlp/"},
    {"type_name": "动画片", "type_id": "30", "type_slug": "/dy/donghuapian/"},
    {"type_name": "电视剧", "type_id": "50", "type_slug": "/dsj/"},
    {"type_name": "动漫", "type_id": "60", "type_slug": "/dmjj/"},
    {"type_name": "短剧", "type_id": "70", "type_slug": "/duanju/"},
    {"type_name": "综艺", "type_id": "80", "type_slug": "/zyjm/"},
]
SLUG2NAME = {c["type_slug"]: c["type_name"] for c in CLASSES}
ID2SLUG = {c["type_id"]: c["type_slug"] for c in CLASSES}

# 通用排序筛选器(帝国CMS动态接口 orderby 参数)
_BY_FILTER = {"key": "by", "name": "排序", "value": [
    {"n": "最新", "v": "newstime"},
    {"n": "人气", "v": "onclick"},
]}

# 线路显示名称映射
LINE_NAMES = {
    "magnet": "磁力下载",
    "xunlei": "迅雷云盘",
    "quark": "夸克云盘",
    "baidu": "百度云盘",
    "115": "115网盘",
    "other": "其他来源",
}


def build_filters():
    filters = {}
    for c in CLASSES:
        filters[c["type_id"]] = [_BY_FILTER]
    return filters


class Spider(Spider):

    def getName(self):
        return SITE_NAME

    # ===== 初始化 =====
    def init(self, extend=""):
        if isinstance(extend, list):
            self.extend = ""
        else:
            self.extend = extend or ""

        self.header = {
            "User-Agent": UA,
            "Referer": HOST + "/dy/",
            "Accept": "text/html,application/json,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }

        # 首页缓存
        self._home_cache = []
        self._home_cache_time = 0

    # ===== 网络工具 =====
    def _rsp_text(self, rsp):
        try:
            return rsp.text
        except Exception:
            try:
                return rsp.content.decode('utf-8', 'ignore')
            except Exception:
                return ""

    def _status(self, rsp):
        try:
            return int(rsp.status_code)
        except Exception:
            return 0

    def _get_html(self, url, referer=None, timeout=12):
        headers = dict(self.header)
        if referer:
            headers["Referer"] = referer
        try:
            rsp = self.fetch(url, headers=headers, timeout=timeout)
            if self._status(rsp) != 200:
                return ""
            return self._rsp_text(rsp)
        except Exception:
            return ""

    def _post_html(self, url, data, referer=None, timeout=12):
        headers = dict(self.header)
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        if referer:
            headers["Referer"] = referer
        try:
            rsp = self.fetch(url, headers=headers, data=data, timeout=timeout, method='POST')
            if self._status(rsp) != 200:
                return ""
            return self._rsp_text(rsp)
        except Exception:
            return ""

    def _match(self, pattern, text, flags=0):
        m = re.search(pattern, text, flags)
        return m.group(1) if m else ""

    def _unescape(self, s):
        if not s:
            return ""
        try:
            import html as _h
            for _ in range(3):
                t = _h.unescape(s)
                if t == s:
                    break
                s = t
        except Exception:
            pass
        return s.strip()

    def _abs(self, url):
        if not url:
            return ""
        if url.startswith("http"):
            return url
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("/"):
            return HOST + url
        return HOST + "/" + url

    def _extract_referer(self, url):
        try:
            if "://" in url:
                scheme = url.split("://")[0]
                host = url.split("://")[1].split("/")[0]
                return scheme + "://" + host + "/"
        except Exception:
            pass
        return HOST + "/"

    # ===== 列表页解析 (帝国CMS dygang模板) =====
    def _parse_list_html(self, html):
        """解析 ul > li.p1.m1 卡片 -> (cards, next_url)
        vod_id 存详情页相对路径 /dy/bangumi/24938.html
        """
        cards = []
        next_url = ""
        if not html:
            return cards, next_url
        try:
            # 卡片: <li class="p1 m1"><a class="link-hover" href="..." title="...">
            #        <img class="lazy" data-original="封面" ...></a></li>
            blocks = re.findall(
                r'<li class="p1 m1">\s*<a class="link-hover" href="([^"]+)" title="([^"]*)"[^>]*>'
                r'.*?<img[^>]*data-original="([^"]*)"[^>]*>'
                r'.*?<p class="other"><i>([^<]*)</i></p>',
                html, re.S)
            seen = set()
            for href, title, pic, remark in blocks:
                name = self._unescape(title)
                if not name or href in seen:
                    continue
                seen.add(href)
                p = self._unescape(pic)
                if p and not p.startswith("http"):
                    p = self._abs(p)
                cards.append({
                    "vod_id": href,
                    "vod_name": name,
                    "vod_pic": p,
                    "vod_remarks": self._unescape(remark) or "HD",
                })
        except Exception:
            pass

        # 下一页链接 (帝国CMS分页: <a href="...index_2.html">下一页</a>)
        try:
            nxt = re.search(r'<a[^>]+href="([^"]+)"[^>]*>\s*(?:下一页|&gt;|»| NEXT )', html, re.I)
            if nxt:
                next_url = nxt.group(1)
        except Exception:
            pass
        return cards, next_url

    def _first_page_url(self, tid):
        slug = ID2SLUG.get(str(tid), "/dy/")
        return HOST + slug

    def _page_url(self, tid, pg):
        """取第pg页URL: 静态分页 slug + index_{pg}.html"""
        slug = ID2SLUG.get(str(tid), "/dy/")
        if pg <= 1:
            return HOST + slug
        return HOST + slug + "index_%d.html" % pg

    # ===== 详情页解析 (帝国CMS ◎字段格式) =====
    def _parse_detail_html(self, html, vod_id):
        if not html:
            return None
        try:
            # 片名: 优先面包屑最后一段, 否则 <title>
            name = self._unescape(self._match(
                r'<h1 class="title"[^>]*>.*?»\s*<a[^>]*>([^<]+)</a>', html, re.S))
            if not name:
                name = self._unescape(self._match(r'<title>([^<|-]+)', html))
            if not name:
                return None

            # 海报: div.ct-l img
            pic = self._match(r'<div class="ct-l">\s*<p>\s*<img[^>]+src="([^"]+)"', html, re.S)
            pic = self._abs(self._unescape(pic))

            # ◎字段解析
            year = self._match(r'◎年\s*代[：:]\s*(\d{4})', html)
            area = self._unescape(self._match(r'◎产\s*地[：:]\s*([^\n<]+)', html))
            category = self._unescape(self._match(r'◎类\s*别[：:]\s*([^\n<]+)', html))
            release_date = self._unescape(self._match(r'◎上映日期[：:]\s*([^\n<]+)', html))
            director = self._unescape(self._match(r'◎导\s*演[：:]\s*([^\n<]+)', html))

            # 主演: ◎主 演 行 + 后续连续 div(无◎前缀的行)
            actor = ""
            m_actor = re.search(r'◎主\s*演[：:]\s*(.+?)(?=◎|\s*<div>\s*◎|</div>\s*</div>)', html, re.S)
            if m_actor:
                raw = m_actor.group(1)
                lines = re.findall(r'<div[^>]*>([^<]*)</div>', raw, re.S)
                parts = []
                for ln in lines:
                    ln = self._unescape(ln)
                    if ln and not ln.startswith("◎"):
                        parts.append(ln)
                actor = " / ".join(parts[:15])

            # 简介: ◎简 介 之后的连续 div
            content = ""
            m_intro = re.search(r'◎简\s*介.*?</div>\s*(.+?)(?=◎|</div>\s*</div>|猜你喜欢)', html, re.S)
            if m_intro:
                raw = m_intro.group(1)
                lines = re.findall(r'<div[^>]*>([^<]*)</div>', raw, re.S)
                content = " ".join(self._unescape(ln) for ln in lines if ln.strip())
            content = re.sub(r'<[^>]+>', '', content or '')[:500]
            if not content:
                content = self._unescape(self._match(r'<meta name="description"\s+content="([^"]+)"', html))[:500]

            # 播放线路: 磁力 + 云盘链接
            play_from = []
            play_url = []
            magnet_eps = []
            xunlei_eps = []
            quark_eps = []
            baidu_eps = []
            other_eps = []

            # 磁力链接: 从 <a href="magnet:...">标签文本</a> 提取
            # 同时解决两个问题:
            #   1. &amp; HTML实体未反编码 → magnet链接无效
            #   2. 用 <a> 标签文本做集名(如"1080p.HD国语中字无水印.mp4"),
            #      而非 dn= 参数中的 URL编码乱码
            magnet_tags = re.findall(
                r'<a[^>]+href="(magnet:\?xt=[^"]+)"[^>]*>([^<]*)</a>', html)
            # 也兼容无 <a> 标签包裹的裸磁力链接
            bare_magnets = re.findall(r'(magnet:\?xt=[^"\s<>]+)', html)
            magnet_items = []  # (label, magnet_url)
            seen_magnet = set()
            for href, text in magnet_tags:
                url = self._unescape(href)  # &amp; → &
                if url in seen_magnet:
                    continue
                seen_magnet.add(url)
                label = self._unescape(text) if text.strip() else ""
                if not label:
                    # 回退到 dn= 参数, 并URL解码
                    dn = self._match(r'dn=([^&]+)', url)
                    if dn:
                        try:
                            label = self._unescape(dn)
                        except Exception:
                            label = dn
                if not label:
                    label = "磁力链接%d" % (len(magnet_items) + 1)
                magnet_items.append((label, url))
            # 补充裸磁力链接(不在<a>标签中的)
            for m in bare_magnets:
                url = self._unescape(m)
                if url in seen_magnet:
                    continue
                seen_magnet.add(url)
                dn = self._match(r'dn=([^&]+)', url)
                if dn:
                    try:
                        label = self._unescape(dn)
                    except Exception:
                        label = dn
                else:
                    label = "磁力链接%d" % (len(magnet_items) + 1)
                magnet_items.append((label, url))
            # 限制集数上限, 避免单页数百集卡顿
            for label, url in magnet_items[:200]:
                magnet_eps.append("%s$%s" % (label, url))

            # 云盘链接: 同样需要反编码 &amp;
            links = re.findall(r'(https?://pan\.[^"<\s]+)', html)
            seen = set(seen_magnet)  # 复用磁力去重集合
            for link in links:
                link = self._unescape(link.rstrip("',\")"))
                if link in seen:
                    continue
                seen.add(link)
                if "xunlei" in link:
                    xunlei_eps.append("迅雷云盘$%s" % link)
                elif "quark" in link:
                    quark_eps.append("夸克云盘$%s" % link)
                elif "baidu" in link:
                    baidu_eps.append("百度云盘$%s" % link)
                else:
                    other_eps.append("网盘资源$%s" % link)

            if magnet_eps:
                play_from.append(LINE_NAMES["magnet"])
                play_url.append("#".join(magnet_eps))
            if xunlei_eps:
                play_from.append(LINE_NAMES["xunlei"])
                play_url.append("#".join(xunlei_eps))
            if quark_eps:
                play_from.append(LINE_NAMES["quark"])
                play_url.append("#".join(quark_eps))
            if baidu_eps:
                play_from.append(LINE_NAMES["baidu"])
                play_url.append("#".join(baidu_eps))
            if other_eps:
                play_from.append(LINE_NAMES["other"])
                play_url.append("#".join(other_eps))

            # 兜底: 全页扫所有链接
            if not play_url:
                all_links = re.findall(r'(magnet:\?xt=[^"\s<>]+|https?://pan\.[^"<\s]+|ed2k://[^"\s<>]+)', html)
                for link in all_links:
                    link = self._unescape(link.rstrip("',\")"))
                    if link in seen:
                        continue
                    seen.add(link)
                    other_eps.append("资源链接$%s" % link)
                if other_eps:
                    play_from.append(LINE_NAMES["other"])
                    play_url.append("#".join(other_eps))

            # 备注: 优先上映日期, 否则年代
            remark = release_date.split("(")[0].strip() if release_date else (year or "HD")

            vod = {
                "vod_id": vod_id,
                "vod_name": name,
                "vod_pic": pic,
                "type_name": category,
                "vod_year": year,
                "vod_area": area,
                "vod_remarks": remark,
                "vod_actor": actor,
                "vod_director": director,
                "vod_content": content,
                "vod_play_from": "$$$".join(play_from) if play_from else SITE_NAME,
                "vod_play_url": "$$$".join(play_url),
            }
            return vod if play_url else None
        except Exception:
            return None

    # ============================================================
    # 首页
    # ============================================================

    def homeContent(self, filter):
        classes = [{"type_name": c["type_name"], "type_id": c["type_id"]} for c in CLASSES]
        return {
            "class": classes,
            "filters": build_filters(),
        }

    def homeVideoContent(self):
        now = int(time.time())
        if self._home_cache and now - self._home_cache_time < 300:
            return {"list": self._home_cache[:72]}

        videos = []
        # 抓取电影首页
        html = self._get_html(HOST + "/dy/", timeout=12)
        cards, _ = self._parse_list_html(html)
        videos = cards

        # 首页不够则补充电视剧
        if len(videos) < 30:
            html2 = self._get_html(HOST + "/dsj/", timeout=12)
            cards2, _ = self._parse_list_html(html2)
            videos.extend(cards2)

        self._home_cache = videos[:72]
        self._home_cache_time = now
        return {"list": self._home_cache}

    # ============================================================
    # 分类列表
    # ============================================================

    def categoryContent(self, tid, pg, filter, extend):
        try:
            tid = str(tid)
            page = int(pg or 1)
            if page < 1:
                page = 1

            # 排序参数
            by = "newstime"
            if extend:
                if isinstance(extend, dict):
                    by = extend.get("by", "newstime")
                elif isinstance(extend, str):
                    try:
                        import json
                        ext = json.loads(extend)
                        by = ext.get("by", "newstime")
                    except Exception:
                        pass

            # 静态分页URL
            cur_url = self._page_url(tid, page)
            html = self._get_html(cur_url, timeout=12)
            cards, next_url = self._parse_list_html(html)

            # 如果静态页为空, 尝试帝国CMS动态接口
            if not cards:
                slug = ID2SLUG.get(tid, "/dy/")
                classid = tid
                api_url = HOST + "/e/action/ListInfo.php?classid=%s&tempid=1&orderby=%s&line=30&page=%d" % (classid, by, page)
                html = self._get_html(api_url, referer=HOST + slug, timeout=12)
                cards, next_url = self._parse_list_html(html)

            pagecount = page
            if next_url:
                if not next_url.startswith("http"):
                    next_url = self._abs(next_url)
                pagecount = page + 1
            elif cards:
                # 静态分页: 有数据则至少还有下一页可探测
                pagecount = page + 1

            return {
                "list": cards,
                "page": page,
                "pagecount": pagecount,
                "limit": 30,
                "total": len(cards),
            }
        except Exception:
            return {"page": 1, "pagecount": 1, "limit": 30, "total": 0, "list": []}

    # ============================================================
    # 详情页
    # ============================================================

    def detailContent(self, ids):
        if isinstance(ids, str):
            ids = [ids]
        vod_id = str(ids[0])

        detail_url = self._abs(vod_id) if vod_id.startswith("/") else HOST + "/" + vod_id
        for attempt in range(3):
            html = self._get_html(detail_url, referer=HOST + "/dy/", timeout=12)
            vod = self._parse_detail_html(html, vod_id)
            if vod:
                return {"list": [vod]}
            time.sleep(0.5)
        return {"list": []}

    # ============================================================
    # 搜索 (帝国CMS POST 搜索 + GET 降级)
    # ============================================================

    def searchContent(self, key, quick, pg="1"):
        """TVBox T3 搜索接口（兼容单页搜索）"""
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, pg="1"):
        """TVBox T4 分页搜索接口

        帝国CMS搜索：
          POST /e/search/index.php
          参数: keyboard=关键词 & show=title,zhuyan & tempid=1

        搜索结果页使用与分类列表相同的 li.p1.m1 卡片结构，
        由 _parse_list_html 统一解析。
        该站搜索模板不支持分页，所有结果在一页内返回。
        """
        try:
            page = int(pg or 1)
            key = str(key or "").strip()
            if not key:
                return {"page": "1", "pagecount": "0", "limit": "30", "total": "0", "list": []}

            # 1. POST 搜索（帝国CMS标准方式）
            cards = self._search_post(key, page)

            # 2. POST 失败则降级为 GET 搜索
            if not cards:
                cards = self._search_get(key)

            return {
                "page": str(page),
                "pagecount": "1" if cards else "0",
                "limit": "30",
                "total": len(cards) if cards else 0,
                "list": cards or [],
            }
        except Exception:
            return {"page": "1", "pagecount": "0", "limit": "30", "total": "0", "list": []}

    def _search_post(self, key, page=1):
        """帝国CMS POST 搜索：/e/search/index.php"""
        search_url = HOST + "/e/search/index.php"
        # URL编码为字符串，兼容真实 TVBox Spider.fetch 环境
        data = urlencode({
            "keyboard": key,
            "show": "title,zhuyan",
            "tempid": "1",
            "submit": "submit",
        })
        if page > 1:
            data += "&page=" + str(page)

        html = self._post_html(search_url, data=data, referer=HOST + "/dy/", timeout=12)
        if not html:
            return []

        # 检测空结果页（帝国CMS搜索无结果时的提示）
        if any(x in html for x in ("没有找到", "暂无", "无结果", "0条结果")):
            return []

        cards, _ = self._parse_list_html(html)
        return cards

    def _search_get(self, key):
        """GET 搜索降级方案：/e/search/?searchget=1&keyboard=关键词&show=title"""
        encoded = quote(key)
        search_url = HOST + "/e/search/?searchget=1&keyboard=%s&show=title,zhuyan&tempid=1" % encoded
        html = self._get_html(search_url, referer=HOST + "/dy/", timeout=12)
        if not html:
            return []
        if any(x in html for x in ("没有找到", "暂无", "无结果", "0条结果")):
            return []
        cards, _ = self._parse_list_html(html)
        return cards

    # ============================================================
    # 播放解析
    # ============================================================

    def playerContent(self, flag, id, vipFlags):
        if not id:
            return {"parse": 0, "playUrl": "", "url": ""}

        # 反编码 HTML 实体（&amp; → &）+ 去除转义斜杠
        play_url = self._unescape(str(id).replace("\\/", "/"))

        # 1. 磁力链接 → 交播放器/下载器处理
        if play_url.startswith("magnet:"):
            return {
                "parse": 0,
                "playUrl": "",
                "url": play_url,
                "header": {"User-Agent": UA, "Referer": HOST + "/"},
            }

        # 2. 云盘链接 → 浏览器打开
        if "pan." in play_url or "cloud" in play_url:
            return {
                "parse": 1,
                "playUrl": "",
                "url": play_url,
                "header": {"User-Agent": UA, "Referer": HOST + "/"},
            }

        # 3. ed2k 等其他协议
        if play_url.startswith("ed2k://") or play_url.startswith("thunder://"):
            return {
                "parse": 0,
                "playUrl": "",
                "url": play_url,
                "header": {"User-Agent": UA, "Referer": HOST + "/"},
            }

        # 4. 站内页面 → 嗅探
        if play_url.startswith("/") or HOST in play_url:
            full = self._abs(play_url) if play_url.startswith("/") else play_url
            return {
                "parse": 1,
                "playUrl": "",
                "url": full,
                "header": {"User-Agent": UA, "Referer": HOST + "/"},
            }

        # 5. 其他URL → 原样返回
        return {
            "parse": 0,
            "playUrl": "",
            "url": play_url,
            "header": {"User-Agent": UA, "Referer": HOST + "/"},
        }

    # ===== 本地代理 =====
    def localProxy(self, param):
        return [200, "video/MP2T", b"", ""]

    # ===== 清理 =====
    def destroy(self):
        pass

    def close(self):
        self.destroy()
