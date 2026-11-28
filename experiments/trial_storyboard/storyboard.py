# Storyboard test: "The Proceeding" (working title). Z-Image-Turbo (Tongyi-MAI, Apache-2.0), 8 panels, one per prompt.
import os, time, torch, zipfile
from PIL import Image, ImageDraw
from diffusers import DiffusionPipeline

# One line sets the look of every panel. Swap it to try another style.
STYLE = ("Grainy black-and-white charcoal and graphite drawing, heavy smudged shadows, stark institutional architecture, "
         "1950s Eastern European bureaucracy, the mood of a Kafka illustration, cinematic wide composition, no text, no letters, no writing.")
ACCUSED = "a thin grey-haired man in his fifties in an oversized grey suit, sunken eyes, hands that never stop holding his hat"

PANELS = [
    ("01_summons", f"Dawn in a cramped kitchen. {ACCUSED} sits at the table holding an official envelope sealed with wax; the letter in his other hand is completely blank."),
    ("02_steps", "A colossal brutalist courthouse whose stone steps rise endlessly into fog; one small figure in a grey suit climbing near the bottom."),
    ("03_waiting", f"A vast waiting room with rows of benches; every seated man is the same man, {ACCUSED}, each holding the same blank envelope, all facing the same closed door."),
    ("04_court", "An enormous courtroom seen from the dock: the judge's bench rises so high that its top disappears into darkness; the jury box is empty; a stenographer types on a machine that has no paper."),
    ("05_counsel", f"Close-up at the defence table: {ACCUSED} turns to his lawyer, whose face is completely smooth and featureless; the lawyer's hands rest on a closed, empty file."),
    ("06_charge", "A court clerk reads from a scroll that unrolls across the courtroom floor, out through the doors and down a corridor; the marks on it are not letters, only scratches."),
    ("07_gallery", f"The public gallery is filled with plaster figures, grey and identical, staring forward; in the front row one of them is a plaster copy of {ACCUSED}."),
    ("08_verdict", f"Workmen calmly dismantle the courtroom around {ACCUSED}, who still sits in the dock; the walls are painted stage flats, and behind them stands another identical courtroom, waiting."),
]
W, H, STEPS, SEED = 1344, 768, 9, 1234

gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none"
bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
dtype = torch.bfloat16 if bf16 else torch.float16
print("GPU:", gpu, "| dtype:", dtype)
pipe = DiffusionPipeline.from_pretrained("Tongyi-MAI/Z-Image-Turbo", torch_dtype=dtype, low_cpu_mem_usage=True)
pipe.enable_model_cpu_offload()          # keeps only the active part on the GPU, so it fits a 16 GB card

os.makedirs("storyboard", exist_ok=True)
paths = []
for i, (name, scene) in enumerate(PANELS):
    t0 = time.time()
    g = torch.Generator("cpu").manual_seed(SEED + i)
    img = pipe(prompt=f"{scene} {STYLE}", height=H, width=W, num_inference_steps=STEPS, guidance_scale=0.0, generator=g).images[0]
    if max(img.convert("L").getextrema()) < 8:
        raise SystemExit("The images are coming out black: this card can't run the model in float16. "
                         "Switch the runtime to an L4 GPU (Runtime > Change runtime type) and run again.")
    p = f"storyboard/{name}.png"; img.save(p); paths.append(p)
    print(f"[{i + 1}/{len(PANELS)}] {name} ({time.time() - t0:.0f} s)")

# one sheet with all eight, numbered, for a quick look
tw, th = W // 3, H // 3
sheet = Image.new("RGB", (tw * 4 + 50, th * 2 + 30), "white"); d = ImageDraw.Draw(sheet)
for i, p in enumerate(paths):
    x, y = 10 + (i % 4) * (tw + 10), 10 + (i // 4) * (th + 10)
    sheet.paste(Image.open(p).resize((tw, th)), (x, y)); d.text((x + 6, y + 4), str(i + 1), fill="red")
sheet.save("storyboard/sheet.jpg", quality=90)
with zipfile.ZipFile("storyboard.zip", "w") as z:
    for p in paths + ["storyboard/sheet.jpg"]:
        z.write(p)
print("done:", os.path.getsize("storyboard.zip") // 1_000_000, "MB")
