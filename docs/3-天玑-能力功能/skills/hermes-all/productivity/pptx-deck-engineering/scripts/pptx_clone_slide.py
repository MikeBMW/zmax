#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""python-pptx helpers: clone a slide (incl. image rels) & set text preserving run format.

用法:
    from pptx import Presentation
    from pptx_clone_slide import clone_slide, fill_text
    prs = Presentation(template_pptx)
    tpl = prs.slides[0]
    fill_text(list(tpl.shapes)[1], "新标题")
    for d in more_data:
        s = clone_slide(prs, tpl)
        fill_text(list(s.shapes)[1], d["title"])
    prs.save(out_pptx)
"""
import copy

_RA = ("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed",
       "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}link",
       "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")


def clone_slide(prs, src_slide):
    """Deep-copy every shape of src_slide into a new slide on the same layout.
    Image/media relationships are remapped so backgrounds/pictures keep working."""
    dest = prs.slides.add_slide(src_slide.slide_layout)
    for sh in list(dest.shapes):
        sh._element.getparent().remove(sh._element)
    rel_map = {}
    for rId, rel in src_slide.part.rels.items():
        if rel.reltype.endswith("image") or rel.reltype.endswith("media"):
            rel_map[rId] = dest.part.relate_to(rel._target, rel.reltype)
    for sh in src_slide.shapes:
        el = copy.deepcopy(sh._element)
        for e in el.iter():
            for a in _RA:
                v = e.get(a)
                if v in rel_map:
                    e.set(a, rel_map[v])
        dest.shapes._spTree.append(el)
    return dest


def fill_text(shape, text):
    """Replace shape text, keeping the first run's formatting.
    text with '\\n' maps to multiple paragraphs (clone last paragraph XML if needed)."""
    tf = shape.text_frame
    lines = str(text).split("\n")
    while len(tf.paragraphs) < len(lines):
        tf._txBody.append(copy.deepcopy(tf.paragraphs[-1]._p))
    while len(tf.paragraphs) > len(lines):
        p = tf.paragraphs[-1]._p
        p.getparent().remove(p)
    for i, line in enumerate(lines):
        runs = tf.paragraphs[i].runs
        if runs:
            runs[0].text = line
            for r in runs[1:]:
                r._r.getparent().remove(r._r)
        else:
            tf.paragraphs[i].add_run().text = line
