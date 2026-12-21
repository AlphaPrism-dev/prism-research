# A 4K sensor readout from a tiny Sony camera

We got the Sony ZV-E10 to send live 4K sensor data directly to a Windows computer, without going through its normal photo or video recording path.

The result is a **3840 × 2160 Bayer RAW stream at about 12 frames per second**. Bayer RAW is the mosaic of red, green, and blue measurements read from the sensor, before the camera turns it into a finished color image. A small program on the computer assembles the incoming data and makes a live preview.

## Why this is exciting

Most cameras keep the sensor readout inside their image pipeline. We worked from the hardware upward and found a way to initialize the sensor path, move frames through the camera’s image processor, and carry them over USB to a computer. This gives us direct access to image data that the camera normally processes internally.

The live capture path runs without ZVOS or Sony’s usual recording pipeline. The experiment still uses the camera’s Senser service environment to start the hardware, so this is a research prototype rather than a replacement camera operating system.

## What we measured

In a sustained test, the computer received **101 consecutive frames, each with a distinct checksum, at 11.998 frames per second**. The frames were full 3840 × 2160 Bayer RAW, carried as 12-bit W0 samples in 16-bit words.

The computer can display the stream as a color preview. That preview reconstructs color from the Bayer mosaic and fills some blue samples that appear to be missing in the captured data.

## Record a short demo

Connect the camera in USB Mass Storage mode, then run this from the ZV-E10 workspace root (`research/zve10` in Prism Research):

```powershell
python research/device/zve10_ram_boot/preview_rawusb.py --uhd --record-gif .local/out/zve10-4k-preview.gif
```

The preview continues while it records a four-second, 480 × 270 GIF. Use `--gif-seconds 6` to record six seconds. Press **Q** or **Esc** to close the preview. The GIF contains the colorized preview, including its display-only blue-sample interpolation.

## What is still unfinished

This is a working hardware experiment, with real frames arriving over USB. It is not yet 4K24 video. The sensor timing is about 24 frames per second, but the complete capture and transfer path currently delivers about 12.

Some blue samples are missing in parts of the captured image. We have not yet determined whether that comes from the sensor readout, the camera’s processing hardware, or our extraction mapping. The crop and color calibration also need more work, and we have not established that every pixel in every frame is free of capture artifacts.

## The short version

We opened a direct path from the ZV-E10’s sensor hardware to a computer and demonstrated a live **4K Bayer RAW feed at about 12 fps**. That is a major step toward understanding and controlling what this small camera can do beneath its normal video pipeline.
