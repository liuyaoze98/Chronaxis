"""HTML报告各测试共用的检查（HTML-REPORT-01）：把写出的页面用标准库解析一遍，核对标签配对，并取出文字、链接与锚点。

2026-12-27 | [school] liuyaoze。
输入: 一份页面或一段标签的文字。输出: ParsedPage，或标签不配对时的断言错误。
约束: 只用html.parser，不用被测的转义代码；不联网，不打开浏览器。
"""

from html.parser import HTMLParser
import re

# HTML里没有结束标签的元素。
VOID = {'br', 'meta'}
# 会让浏览器去取东西或跳走的属性。
REFERENCES = {'href', 'src', 'srcset', 'data', 'action', 'poster', 'background', 'xlink:href'}


class ParsedPage(HTMLParser):
    """解析结果：全部开始标签、每个元素里的文字、引用与锚点；解析完要求标签全部配对。"""

    def __init__(self, text: str):
        """解析整段文字。参数: text (str): 页面或标签。返回: None。异常: AssertionError为标签不配对。"""
        super().__init__(convert_charrefs=True)
        self.stack = []  # 还没有结束的标签。
        self.tags = []  # (标签名, 属性dict)，按出现的先后。
        self.texts = []  # (所在标签的路径, 文字)。
        self.references = []  # 会发起请求或跳转的属性值。
        self.ids = []  # 全部id。
        self.feed(text)
        self.close()
        if self.stack:
            raise AssertionError('没有结束的标签: ' + ' '.join(self.stack))

    def handle_starttag(self, tag: str, attrs: list) -> None:
        """登记一个开始标签。参数: tag (str): 标签名；attrs (list): (属性名, 值)。返回: None。异常: AssertionError为同一标签有重复属性。"""
        names = [name for name, _ in attrs]
        if len(set(names)) != len(names):
            raise AssertionError('重复的属性: ' + tag)
        values = dict(attrs)
        self.tags.append((tag, values))
        self.references += [value for name, value in attrs if name in REFERENCES]
        self.ids += [value for name, value in attrs if name == 'id']
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        """登记一个自行结束的标签（SVG里的写法）。参数: tag (str): 标签名；attrs (list): 属性。返回: None。异常: 同handle_starttag。"""
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        """核对结束标签与最近一个没结束的标签相同。参数: tag (str): 标签名。返回: None。异常: AssertionError为不配对。"""
        if not self.stack or self.stack[-1] != tag:
            raise AssertionError(f'结束标签{tag}与{self.stack[-1:]}不配对')
        self.stack.pop()

    def handle_data(self, data: str) -> None:
        """登记一段文字。参数: data (str): 解析后的文字（实体已还原）。返回: None。异常: 无。"""
        self.texts.append(('/'.join(self.stack), data))

    def text_in(self, tag: str) -> list:
        """某种标签里直接的文字，去掉只有换行的。参数: tag (str): 标签名。返回: 文字列表。异常: 无。"""
        return [text for path, text in self.texts if path.split('/')[-1] == tag and text.strip('\n')]

    def named(self, tag: str) -> list:
        """某种标签的全部属性。参数: tag (str): 标签名。返回: 属性dict列表，按出现的先后。异常: 无。"""
        return [values for name, values in self.tags if name == tag]


def check_offline(case: 'unittest.TestCase', text: str) -> ParsedPage:
    """核对一份页面能离线打开、不会执行或取来外部的东西。

    参数: case (unittest.TestCase): 用它的断言；text (str): 整个页面。返回: ParsedPage。
    异常: AssertionError为标签不配对、有脚本、有style属性、有事件属性、有外部引用或样式表引用外部文件。
    """
    page = ParsedPage(text)
    case.assertNotIn('<script', text.lower())
    case.assertFalse({'script', 'link', 'img', 'iframe', 'object', 'embed', 'base', 'form'} & {name for name, _ in page.tags})
    for name, values in page.tags:
        # style属性会被内容安全策略挡掉；on开头的是事件脚本。
        case.assertFalse([key for key in values if key == 'style' or key.startswith('on')], name)
    for target in page.references:
        case.assertIsNone(re.match(r'\s*([a-zA-Z][a-zA-Z0-9+.\-]*:|[/\\])', target), target)
        # 页内链接都指得到地方。
        if target.startswith('#'):
            case.assertIn(target[1:], page.ids)
    case.assertEqual(len(page.ids), len(set(page.ids)))
    style = ''.join(page.text_in('style'))
    case.assertNotIn('@import', style)
    case.assertNotIn('url(', style)
    return page
