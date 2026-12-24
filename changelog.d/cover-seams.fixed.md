- AI covers: no more blurred bars with a hard line where the picture starts. The AI was shown the picture lying on a
  blurred copy of itself and often kept that copy. It now starts from plain grey. Every cover is looked at after it is
  painted: a small difference in tone, a thin grey line and a band across a plain sky are evened out, a cover with a line
  is painted once more, and one that still shows a line always waits under Library > Cover review.
- AI covers: a thumbnail that is a sharp picture on its own blurred, enlarged copy is cut to the sharp picture first, so the
  AI continues the art and not the blur. When that picture is almost square, it becomes the cover as it is, without AI.
  A title or logo outside the sharp picture, or across its edge, keeps the whole thumbnail.
- AI covers: lettering close to the edge of the thumbnail is no longer repainted, where the text detector is installed. It is
  put back over the painted cover too, because the painted colours ran into letters right at the edge.
- AI covers: cutting a blank white or black margin off a thumbnail no longer takes lettering with it. A title or a figure on
  plain white or black stays whole; only a margin around a real picture goes.
- Cover review: "Run checks" looks for a seam exactly where the picture ends, and for blur left beside it. Before, it
  looked 24 pixels away and missed most of them. The next run checks every waiting cover again.
