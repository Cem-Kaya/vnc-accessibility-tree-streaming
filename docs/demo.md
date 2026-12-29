# I Made VNC Work With My Screen Reader

[Watch the video on YouTube with English captions (2:35)](https://youtu.be/bXhvT_DSS5Y) · [Try the sample](../README.md#try-the-sample)

## [0:00 — The problem](https://youtu.be/bXhvT_DSS5Y?t=0)

Cem, who is legally blind, explains why a remote desktop can be hard to use. His local reading software needs information about the text and controls inside the remote apps. An ordinary VNC connection gives it an image of those apps.

## [0:28 — Windows with standard VNC](https://youtu.be/bXhvT_DSS5Y?t=28)

A browser shows a remote Windows desktop. Inside it, Microsoft Edge is open to the Wikipedia article about screen readers. Cem can highlight and scroll through the text. When he asks Windows Magnifier to read the paragraph, it says “Image. Image.”

## [0:50 — The same page with accessibility streaming](https://youtu.be/bXhvT_DSS5Y?t=50)

The article looks the same. This time, Magnifier reads the definition of a screen reader aloud. A magnified view in the corner shows the highlight moving from word to word. The picture and the accessibility information update independently as Cem scrolls.

## [1:09 — Reading across Linux windows](https://youtu.be/bXhvT_DSS5Y?t=69)

A text editor and a calculator sit side by side. With standard VNC, Magnifier again reports an image. With streaming on, it reads a sentence in the editor even though the calculator has keyboard focus. Cem also reads menu items, calculator buttons and the result of a calculation.

## [1:48 — How the connection works](https://youtu.be/bXhvT_DSS5Y?t=108)

Cem describes the noVNC web viewer, TigerVNC on Linux and the Windows virtual machine’s QEMU VNC server. The [prototype protocol](../PROTOCOL.md) explains how the browser matches text with the picture.

## [2:03 — A possible use for AI agents](https://youtu.be/bXhvT_DSS5Y?t=123)

The screen returns to Wikipedia. Cem discusses how the same information could help an AI agent work with a remote desktop. He calls this the curb-cut effect, where a change made for accessibility can benefit other users too.
