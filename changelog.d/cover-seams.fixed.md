- AI covers: no more blurred bars with a hard line where the picture starts. The AI was shown the picture lying on a
  blurred copy of itself and often kept that copy. It now starts from plain grey. Every cover is looked at after it is
  painted: a small difference in tone is evened out, one with a line is painted once more, and one that still shows a line
  always waits under Library > Cover review.
- AI covers: a thumbnail that is a sharp picture on its own blurred, enlarged copy is cut to the sharp picture first, so the
  AI continues the art and not the blur. When that picture is almost square, it becomes the cover as it is, without AI.
- Cover review: "Run checks" looks for a seam exactly where the picture ends, and for blur left beside it. Before, it
  looked 24 pixels away and missed most of them. The next run checks every waiting cover again.
