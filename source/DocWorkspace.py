from .HTMLBaseBuilder import HTMLBaseBuilder


PRE_OPEN = '<pre>\n'
PRE_CLOSE = '\n</pre>\n'


class DocWorkspaceBuilder(HTMLBaseBuilder):

    def __init__(self, unique_images, all_footnote_text, pdf_type=None):
        super().__init__(unique_images, all_footnote_text, pdf_type=pdf_type)
        self.page_bodies = []

    def build(self, page, has_side_notes):
        self.current_page_num = int(page.pg_num)
        self.register_pre_page(page)
        self.page_underlines = self.collect_page_underlines(page)

        for watermark in page.watermark_texts:
            self.add_watermark(self.normalize_text(watermark))

        lines = []
        for tb, label in page.all_tbs.items():
            if label == "figure":
                figure_html = self.take_output(self.addFigure, tb, page).rstrip('\n')
                if figure_html:
                    lines.append({'raw': figure_html})
                continue
            for line in self.extract_textlines(tb):
                line['page_num'] = self.current_page_num
                lines.append(line)

        if all('raw' in line for line in lines):
            body = '\n'.join(line['raw'] for line in lines)
        else:
            body = self.take_output(self.render_pre_block, lines)
            body = body.removeprefix(PRE_OPEN).removesuffix(PRE_CLOSE)

        if body:
            self.page_bodies.append(body)

    def take_output(self, render, *args):
        mark = len(self.builder)
        render(*args)
        output = self.builder[mark:]
        self.builder = self.builder[:mark]
        return output

    def get_html(self):
        if self.page_bodies:
            self.builder += PRE_OPEN + '\n'.join(self.page_bodies) + PRE_CLOSE
            self.page_bodies = []
        return self.close_html()
