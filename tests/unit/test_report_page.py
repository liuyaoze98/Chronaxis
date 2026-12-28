"""HTML报告的页面写出（HTML-REPORT-01/A1）：结构、转义、安全规则、数据表上限与边写边出、确定性。

2026-12-27 | [school] liuyaoze。
输入: 测试里直接写的抬头、块与部件（合成），含标签、引号、中日韩文字、控制字符与几百个字符的名称。
输出: 对写出的HTML的断言；解析用标准库html.parser（report_page_check），不用被测代码。
预期依据: 转义后的文字按HTML规则手写；上限说明里的行数由构造的行数直接得出；样式摘要用hashlib另算一遍。
约束: 只写内存里的文字，不落盘、不打开浏览器。
"""

from base64 import b64encode
from hashlib import sha256
import io
import unittest

from chronaxis.report.page import (Column, Facts, Figure, Header, Link, Markup, Notes, Section, State, Table, TableWriter,
                                   escape, write_page)
from report_page_check import ParsedPage, check_offline

# 容易出错的文字：标签、两种引号、&、已经像实体的写法、中日韩文字。
NASTY = '<script>alert(1)</script> "双引号" \'单引号\' a&b &lt; 電流 전압 でんりゅう'
LONG = '很长的信号名_' * 60 + 'x' * 300


def render(sections: list, header: 'Header | None' = None) -> str:
    """写一份页面。参数: sections (list): 各块；header (Header | None): 抬头，None用默认的。返回: 整页文字。异常: 被测代码的异常。"""
    handle = io.StringIO()
    write_page(handle, header or Header('Report', State('completed', 'good'), (('version', '0.6.0'),)), sections)
    return handle.getvalue()


def numbers(count: int) -> list:
    """造一张单列表的若干行。参数: count (int): 行数。返回: [('row 1',), ...]。异常: 无。"""
    return [(f'row {index}',) for index in range(1, count + 1)]


class PageStructureTests(unittest.TestCase):
    """整页的结构、目录与没有内容的块。"""

    def test_blocks_contents_line_and_parts(self):
        """构造五种部件各一个。预期：标签配对；抬头、目录、各块标题按先后出现，目录逐项指向对应的块。参数: 无。返回: None。异常: 断言失败。"""
        text = render([
            Section('run', 'Run', (Facts([('started', '10:00'), ('files', ['a.asc', 'b.asc'])]),)),
            Section('tables', 'Tables', (Table((Column('name'), Column('count', True)), [('x', 3)], title='Counts'),)),
            Section('notes', 'Notes', (Notes(['first', 'second']),)),
            Section('figures', 'Figures', (Figure(Markup('<svg viewBox="0 0 1 1"></svg>'), 'Timeline', 'one row per rule'),))])
        page = check_offline(self, text)
        self.assertTrue(text.startswith('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'))
        self.assertEqual(page.text_in('title'), ['Report'])
        self.assertEqual(page.text_in('h1'), ['Report'])
        self.assertEqual(page.text_in('h2'), ['Run', 'Tables', 'Notes', 'Figures'])
        self.assertEqual(page.text_in('h3'), ['Counts', 'Timeline'])
        self.assertEqual(page.references, ['#run', '#tables', '#notes', '#figures'])
        self.assertEqual(page.text_in('a'), ['Run', 'Tables', 'Notes', 'Figures'])
        self.assertEqual(page.text_in('li'), ['first', 'second'])
        self.assertEqual(page.text_in('figcaption'), ['one row per rule'])
        # 值是列表时每项一行；数字列的表头与格子都带等宽、右对齐的样式类。
        self.assertIn('<td>a.asc<br>b.asc</td>', text)
        self.assertEqual([values.get('class') for values in page.named('td')][-2:], [None, 'n'])

    def test_empty_blocks_leave_no_title_and_no_contents_entry(self):
        """构造每种部件都没有内容的块，夹在两个有内容的块之间。预期：标题与目录里都没有它；全部为空时连目录也没有。参数: 无。返回: None。异常: 断言失败。"""
        empty = Section('empty', 'Nothing here', (Facts([('a', None), ('b', ''), ('c', []), ('d', ())]), Notes([]),
                                                  Table((Column('x'),), iter(())), Figure(Markup(''))))
        page = check_offline(self, render([Section('one', 'One', (Notes(['x']),)), empty, Section('two', 'Two', (Notes(['y']),))]))
        self.assertEqual(page.text_in('h2'), ['One', 'Two'])
        self.assertEqual(page.references, ['#one', '#two'])
        alone = render([Section('empty', 'Nothing here', (Notes([]),))])
        self.assertNotIn('Nothing here', alone)
        self.assertNotIn('<nav', alone)
        check_offline(self, alone)

    def test_empty_parts_inside_a_block_are_skipped(self):
        """构造一块里一张0行的表和一条提示。预期：块照出，0行的表连表头与小标题都不出。参数: 无。返回: None。异常: 断言失败。"""
        text = render([Section('mixed', 'Mixed', (Table((Column('head'),), [], title='No rows'), Notes(['kept'])))])
        self.assertNotIn('No rows', text)
        self.assertNotIn('<table class="data">', text)
        self.assertIn('kept', text)

    def test_wrong_calls_are_refused(self):
        """构造重复的key、不合写法的key、不认识的状态颜色、当成图传进来的普通文字。预期：各自报错，不写出错的页面。参数: 无。返回: None。异常: 断言失败。"""
        with self.assertRaisesRegex(ValueError, 'same key'):
            render([Section('a', 'A', (Notes(['x']),)), Section('a', 'B', (Notes(['y']),))])
        for key in ('', 'A', '1a', 'a b', 'a"b'):
            with self.assertRaisesRegex(ValueError, 'section key'):
                Section(key, 'Title', ())
        with self.assertRaisesRegex(ValueError, 'state kind'):
            State('done', 'green')
        with self.assertRaisesRegex(TypeError, 'Markup'):
            Figure('<svg onload="alert(1)">')


class SafetyTests(unittest.TestCase):
    """转义、内容安全策略与链接。"""

    def test_nasty_text_appears_only_escaped_everywhere(self):
        """构造每个能放文字的位置都放同一段带标签的文字与超长名称。预期：解析后还原成原文，页面里没有一处原样的标签。参数: 无。返回: None。异常: 断言失败。"""
        for value in (NASTY, LONG):
            text = render([
                Section('all', value, (
                    Facts([(value, value), ('list', [value, State(value, 'bad')])], title=value),
                    Table((Column(value), Column(value, True)), [(value, Link(value, 'out/' + 'a.csv'))] * 2, 1, value, title=value),
                    Notes([value], title=value),
                    Figure(Markup('<svg></svg>'), value, value)))],
                Header(value, State(value, 'warning'), ((value, value),)))
            page = check_offline(self, text)
            for tag in ('title', 'h1', 'h2', 'h3', 'th', 'td', 'li', 'figcaption', 'span', 'a'):
                self.assertIn(value, page.text_in(tag), tag)
            self.assertIn(value, ''.join(page.text_in('p')))
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt; &quot;双引号&quot; &#x27;单引号&#x27; a&amp;b &amp;lt; 電流', render(
            [Section('one', 'One', (Notes([NASTY]),))]))

    def test_characters_html_does_not_allow_are_replaced(self):
        """构造控制字符、不成对的代理项与各种换行。预期：不允许的换成U+FFFD，换行统一，结果能写成UTF-8。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(escape('a\x00b\x1bc\x85d\ud800e\udcffg\ufffe'), 'a\ufffdb\ufffdc\ufffdd\ufffde\ufffdg\ufffd')
        self.assertEqual(escape('one\r\ntwo\rthree\nfour\tfive'), 'one\ntwo\nthree\nfour\tfive')
        self.assertEqual(escape('电流 𝄞 é'), '电流 𝄞 é')
        render([Section('one', 'One', (Notes(['bad \udc80 name', Link('bad \udc80', 'bad \udc80.csv')]),))]).encode('utf-8')

    def test_policy_allows_only_the_style_of_this_page(self):
        """预期：策略在样式之前；默认全部禁止；放行的样式摘要与页面里那段样式另算的SHA-256相同；没有放行任何内联脚本或样式的写法。参数: 无。返回: None。异常: 断言失败。"""
        text = render([])
        page = ParsedPage(text)
        policy = next(values['content'] for values in page.named('meta') if values.get('http-equiv') == 'Content-Security-Policy')
        digest = b64encode(sha256(text.split('<style>')[1].split('</style>')[0].encode('utf-8')).digest()).decode()
        self.assertEqual(policy, f"default-src 'none'; style-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'")
        self.assertLess(text.index('Content-Security-Policy'), text.index('<style>'))
        self.assertNotIn('unsafe', text)

    def test_links_accept_only_relative_paths(self):
        """构造绝对路径、盘符、网址、脚本协议与空路径。预期：全部拒绝；相对路径里的空格、中文、?、#按UTF-8百分号编码。参数: 无。返回: None。异常: 断言失败。"""
        for target in ('', '/etc/passwd', '//host/a', '\\\\host\\a', '\\a', 'C:/a.csv', 'C:a.csv', 'http://a/b', 'https://a',
                       'file:///c:/a', 'javascript:alert(1)', 'data:text/html,x', 'mailto:a@b'):
            with self.assertRaisesRegex(ValueError, 'relative path', msg=target):
                Link('x', target)
        # “电”的UTF-8是E7 94 B5，手工核对。
        self.assertEqual(Link('a & b', 'out/电 1#2?.csv').markup(), '<a href="out/%E7%94%B5%201%232%3F.csv">a &amp; b</a>')
        self.assertEqual(Link('x', './run:1.asc').markup(), '<a href="./run%3A1.asc">x</a>')
        self.assertEqual(Link('x', '../job/"a".csv').markup(), '<a href="../job/%22a%22.csv">x</a>')

    def test_style_keeps_wide_tables_and_print_rules(self):
        """静态核对方案第八节“外观”：滚动框、不动的表头、等宽数字、打印时不拆块且保留颜色、只有浅色。参数: 无。返回: None。异常: 断言失败。"""
        style = ''.join(ParsedPage(render([])).text_in('style'))
        for rule in ('.scroll { max-height: 80vh; overflow: auto;', 'position: sticky; top: 0;', 'tabular-nums', 'system-ui',
                     'print-color-adjust: exact;', 'break-inside: avoid;', 'color-scheme: light;'):
            self.assertIn(rule, style)
        self.assertNotIn('prefers-color-scheme', style)


class TableLimitTests(unittest.TestCase):
    """数据表的上限与边写边出。"""

    def table(self, count: int, limit: 'int | None', full: object = None) -> str:
        """写一张单列表。参数: count (int): 行数；limit (int | None): 上限；full (object): 完整内容所在的文件。返回: 页面文字。异常: 被测代码的异常。"""
        return render([Section('rows', 'Rows', (Table((Column('row'),), iter(numbers(count)), limit, full),))])

    def test_at_the_limit_one_more_and_none(self):
        """上限3：3行时全部列出、没有说明；4行时列3行并写明共4行与文件；0行时整块不出现。参数: 无。返回: None。异常: 断言失败。"""
        link = Link('events.csv', 'events.csv')
        exact = ParsedPage(self.table(3, 3, link))
        self.assertEqual(exact.text_in('td')[-3:], ['row 1', 'row 2', 'row 3'])
        self.assertNotIn('Only the first', self.table(3, 3, link))
        over = self.table(4, 3, link)
        self.assertEqual([item for item in ParsedPage(over).text_in('td') if item.startswith('row')], ['row 1', 'row 2', 'row 3'])
        self.assertIn('<p class="more">Only the first 3 of 4 rows are listed. All rows: <a href="events.csv">events.csv</a></p>', over)
        none = self.table(0, 3, link)
        self.assertNotIn('Only the first', none)
        self.assertNotIn('Rows', none)

    def test_counts_use_thousands_separators_and_file_is_optional(self):
        """上限1000、共12345行，没有完整文件。预期：说明里的数带千位分隔，不写文件；上限None时全部列出。参数: 无。返回: None。异常: 断言失败。"""
        text = self.table(12345, 1000)
        self.assertIn('Only the first 1,000 of 12,345 rows are listed.</p>', text)
        self.assertEqual(text.count('<td>row '), 1000)
        self.assertEqual(self.table(1500, None).count('<td>row '), 1500)

    def test_advice_replaces_the_file_when_there_is_none(self):
        """4行只列3行，没有完整文件，给出一段文字、一个链接、一段文字。预期：几段直接相连写在行数后面，文字转义；没有超过上限时不写；
        同时给了完整文件时只写文件。参数: 无。返回: None。异常: 断言失败。"""
        words = ('See ', Link('a&b.txt', 'a&b.txt'), ' <first>.')

        def shown(count: int, full: 'str | None' = None) -> str:
            """写一张上限3行的表。参数: count (int): 行数；full (str | None): 完整内容所在的文件。返回: 页面文字。异常: 被测代码的异常。"""
            return render([Section('rows', 'Rows', (Table((Column('row'),), iter(numbers(count)), 3, full, advice=words),))])
        self.assertIn('Only the first 3 of 4 rows are listed. See <a href="a%26b.txt">a&amp;b.txt</a> &lt;first&gt;.</p>', shown(4))
        self.assertNotIn('See ', shown(3))
        self.assertIn('Only the first 3 of 4 rows are listed. All rows: all.csv</p>', shown(4, 'all.csv'))

    def test_rows_are_written_as_they_are_taken(self):
        """用会计数的迭代器：每取一行，记下此时已经写出多少行。预期：取第n行时前n-1行都已写出（第一行用来判断有没有内容，
        取第二行时它也已写出）；超过上限后照样取完，但不再写。参数: 无。返回: None。异常: 断言失败。"""
        handle = io.StringIO()
        written = []

        def rows():
            """逐行给出5行，并记下取这一行时已经写进页面的行数。参数: 无。返回: 逐行的迭代器。异常: 无。"""
            for row in numbers(5):
                written.append(handle.getvalue().count('<td>row '))
                yield row

        write_page(handle, Header('R', State('x')), [Section('rows', 'Rows', (Table((Column('row'),), rows(), 3),))])
        self.assertEqual(written, [0, 1, 2, 3, 3])
        self.assertIn('Only the first 3 of 5 rows', handle.getvalue())

    def test_writer_takes_rows_one_by_one(self):
        """逐行交给TableWriter与用Table写同样的行。预期：两者写出的表逐字相同；格数不对时报错；负的上限报错。参数: 无。返回: None。异常: 断言失败。"""
        columns = (Column('name'), Column('count', True))
        rows = [('a', 1), ('b', None), ('c', ('x', 'y'))]
        pushed, pulled = io.StringIO(), io.StringIO()
        writer = TableWriter(pushed, columns, 2)
        for row in rows:
            writer.add(row)
        writer.close('all.csv')
        table = Table(columns, rows, 2, 'all.csv')
        self.assertTrue(table.has_content())
        table.write(pulled)
        self.assertEqual(pushed.getvalue(), pulled.getvalue())
        self.assertIn('<tr><td>b</td><td class="n"></td></tr>', pushed.getvalue())
        self.assertIn('Only the first 2 of 3 rows are listed. All rows: all.csv</p>', pushed.getvalue())
        with self.assertRaises(ValueError):
            TableWriter(io.StringIO(), columns, None).add(('only one',))
        with self.assertRaisesRegex(ValueError, 'negative'):
            TableWriter(io.StringIO(), columns, -1)


class DeterminismTests(unittest.TestCase):
    """同样的输入写出同样的内容。"""

    def test_two_pages_from_the_same_input_are_identical(self):
        """同样的内容各写一遍。预期：逐字节相同，换行只有\\n。参数: 无。返回: None。异常: 断言失败。"""
        def page() -> str:
            """写一份含各种部件的页面。参数: 无。返回: 页面文字。异常: 无。"""
            return render([Section('a', NASTY, (Facts([('k', NASTY)]), Table((Column('x', True),), iter(numbers(50)), 10, 'x.csv'), Notes([LONG])))])
        self.assertEqual(page().encode('utf-8'), page().encode('utf-8'))
        self.assertNotIn('\r', page())


if __name__ == '__main__':
    unittest.main()
