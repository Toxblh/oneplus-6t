"""python3 test-vosk.py FILE.wav (16 kHz, mono, s16): what the keyboard would get, without the microphone."""
import asyncio, json, sys, time, wave
from websockets.asyncio.client import connect


async def main():
    w = wave.open(sys.argv[1])
    assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
    t, got = time.monotonic(), []
    async with connect("ws://127.0.0.1:2700", ping_interval=None) as ws:
        print(f"connected in {time.monotonic() - t:.2f} s")
        await ws.send('{"config": {"sample_rate": 16000}}')

        async def read():
            async for m in ws:
                r = json.loads(m)
                if "partial" in r and not hasattr(read, "first"):
                    read.first = time.monotonic() - t
                if "result" in r:
                    got.append(" ".join(x["word"] for x in r["result"]))
        reader = asyncio.create_task(read())
        while b := w.readframes(2000):
            await ws.send(b)
        await ws.send('{"reset": 1}')
        await ws.send('{"eof": 1}')
        await reader
    print(f"first answer {read.first:.2f} s, {w.getnframes() / 16000:.1f} s of sound in {time.monotonic() - t:.2f} s")
    print("\n".join(got))
    assert got, "nothing recognised"

asyncio.run(main())
