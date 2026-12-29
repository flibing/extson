# coding=utf-8
#!/usr/bin/python
import sys
sys.path.append('..')
from base.spider import Spider as BaseSpider
import json
import re
import requests
import urllib.parse
import ssl

ssl._create_default_https_context = ssl._create_unverified_context

class Spider(BaseSpider):
    def getName(self):
        return "4k影视"

    def init(self, extend=""):
        print("============{0}============".format(extend))
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def homeContent(self, filter):
        cateManual = {
            "电视剧": "tv",
            "电影": "movie",
            "动漫": "anime",
        }
        classes = []
        for k, v in cateManual.items():
            classes.append({
                'type_name': k,
                'type_id': v
            })
        result = {
            'class': classes,
            'filters': self.config.get("filter", {})
        }
        return result

    def homeVideoContent(self):
        """首页：直接调用tv分类第一页，如需真正首页推荐需要改url为首页"""
        return self.categoryContent('tv', '1', False, {})

    def _parsePage(self, html):
        videos = []
        vod_ids = re.findall(r'data-vod-id="([^"]+)"', html)
        for vid in vod_ids:
            pos = html.find(f'data-vod-id="{vid}"')
            if pos == -1:
                continue
            block = html[pos:pos+3500]

            title = ''
            title_match = re.search(r'<h3[^>]*class="[^"]*truncate[^"]*"[^>]*>([^<]+)</h3>', block)
            if title_match:
                title = title_match.group(1).strip()

            pic = ''
            pic_match = re.search(r'data-src="([^"]+)"', block)
            if pic_match:
                pic = pic_match.group(1).replace('&amp;', '&')

            remarks = ''
            remark_match = re.search(r'<span[^>]*class="[^"]*absolute bottom-0[^"]*"[^>]*>([^<]+)</span>', block)
            if remark_match:
                remarks = remark_match.group(1).strip()

            if title and vid:
                vid_str = f"{vid}###{title}###{pic}###{remarks}"
                videos.append({
                    "vod_id": vid_str,
                    "vod_name": title,
                    "vod_pic": pic,
                    "vod_remarks": remarks
                })
        return videos

    def categoryContent(self, tid, pg, filter, extend):
        result = {'list': []}
        videos = []
        try:
            page = int(pg)
            base_url = f'https://www.4kvm.top/{tid}'
            if page > 1:
                url = f'https://www.4kvm.top/{tid}/page/{page}'
            else:
                url = base_url

            rsp = requests.get(url, headers=self.header, timeout=15, verify=False)
            html = rsp.text
            videos = self._parsePage(html)

            # 判断下一页是否存在
            next_page_url = f'/{tid}/page/{page+1}'
            has_next = next_page_url in html

            result['page'] = page
            result['pagecount'] = page + 1 if has_next else page
            result['limit'] = len(videos)
            result['total'] = 9999

        except Exception as e:
            print("分类获取失败:", e)
        result['list'] = videos
        return result

    def detailContent(self, array):
        result = {'list': []}
        try:
            parts = array[0].split('###')
            vod_id = parts[0]
            title = parts[1] if len(parts) > 1 else ''
            pic = parts[2] if len(parts) > 2 else ''
            remarks = parts[3] if len(parts) > 3 else ''

            url = f'https://www.4kvm.top/play/{vod_id}'
            rsp = requests.get(url, headers=self.header, timeout=15, verify=False)
            html = rsp.text

            content = ''
            desc_match = re.search(r'<meta name="description" content="([^"]*)"', html)
            if desc_match:
                content = desc_match.group(1)

            year = ''
            year_match = re.search(r'<meta[^>]*keywords="[^"]*,(\d{4}),', html)
            if year_match:
                year = year_match.group(1)

            type_name = ''
            type_match = re.search(r'<meta[^>]*keywords="[^"]*,([^,]+),[^,]*,[^,]*,[^"]*"', html)
            if type_match:
                type_name = type_match.group(1)

            episodes = self._parseEpisodes(html)

            play_url = ""
            if len(episodes) > 0:
                play_items = []
                for ep in episodes:
                    ep_name = ep.get("name", "")
                    ep_url = ep.get("url", "")
                    if ep_name and ep_url:
                        play_items.append(f"{ep_name}$https://www.4kvm.top{ep_url}")
                play_url = '#'.join(play_items)
            else:
                play_url = f"{title}${url}"

            vod = {
                "vod_id": array[0],
                "vod_name": title,
                "vod_pic": pic,
                "type_name": type_name,
                "vod_year": year,
                "vod_area": "",
                "vod_remarks": remarks,
                "vod_actor": "",
                "vod_director": "",
                "vod_content": content,
                "vod_play_from": "4k影视",
                "vod_play_url": play_url
            }
            result['list'] = [vod]
        except Exception as e:
            print("详情获取失败:", e)
            import traceback
            traceback.print_exc()
        return result

    def _parseEpisodes(self, html):
        episodes = []
        try:
            pattern1 = r'<a[^>]*href="(/play/[^"]+)"[^>]*data-episode="(\d+)"[^>]*>'
            matches = re.findall(pattern1, html, re.IGNORECASE)
            if matches:
                for url, ep_num in matches:
                    episodes.append({"url": url, "name": f"第{ep_num}集"})
                episodes.sort(key=lambda x: int(re.search(r'(\d+)', x['name']).group(1)))
                return episodes

            pattern3 = r'<a[^>]*class="[^"]*episode-link[^"]*"[^>]*href="(/play/[^"]+)"[^>]*>.*?(\d+).*?</a>'
            matches = re.findall(pattern3, html, re.IGNORECASE | re.DOTALL)
            if matches:
                for url, ep_num in matches:
                    episodes.append({"url": url, "name": f"第{ep_num}集"})
                episodes.sort(key=lambda x: int(re.search(r'(\d+)', x['name']).group(1)))
                return episodes

            pattern4 = r'href="(/play/[a-zA-Z0-9]+)"[^>]*>(\d+)</a>'
            matches = re.findall(pattern4, html)
            seen = set()
            for url, ep_num in matches:
                if url in seen:
                    continue
                seen.add(url)
                episodes.append({"url": url, "name": f"第{ep_num}集"})
            if episodes:
                episodes.sort(key=lambda x: int(re.search(r'(\d+)', x['name']).group(1)))
            return episodes
        except Exception as e:
            print("解析剧集失败:", e)
        return episodes

    def searchContent(self, key, quick, page="1"):
        """修复：支持搜索分页"""
        result = {'list': []}
        try:
            p = int(page)
            encoded_key = urllib.parse.quote(key)
            if p > 1:
                url = f'https://www.4kvm.top/search?q={encoded_key}&page={p}'
            else:
                url = f'https://www.4kvm.top/search?q={encoded_key}'
            rsp = requests.get(url, headers=self.header, timeout=15, verify=False)
            videos = self._parsePage(rsp.text)
            result['list'] = videos
            result['page'] = p
            result['pagecount'] = p+1 if "next" in rsp.text else p
            result['limit'] = len(videos)
            result['total'] = 9999
        except Exception as e:
            print("搜索失败:", e)
        return result

    def playerContent(self, flag, id, vipFlags):
        """WASM加密站点，必须开启webview解析 parse=1"""
        try:
            return {
                "parse": 1,
                "playUrl": "",
                "url": id,
                "header": {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Safari/537.36',
                    'Referer': 'https://www.4kvm.top/',
                }
            }
        except Exception as e:
            print("播放器解析失败:", e)
            return {"parse": 0, "url": ""}

    def localProxy(self, param):
        """修复：原代码action未定义，补齐基类代理占位"""
        return None

    config = {
        "player": {},
        "filter": {
            "tv": [],
            "movie": [],
            "anime": []
        }
    }
    header = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Safari/537.36 Edg/117.0.0.0',
        'Referer': 'https://www.4kvm.top/',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    }
