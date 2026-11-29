# Slide loader animation

Animation of the slide-loader design adopted by the team (Nov 2026), without text in the frames:
four slides are dropped into the tower and stack up. The blue carrier, driven by the NEMA 17
through gear and rack (seen through the cut-open side), pushes the bottom slide out along two
rails and stops it under the camera field by field with the LED on. It then pushes the slide onto
the yellow output platform: the three springs on each side press down under the slide, the slide is
lifted off by hand, the springs rise, and only then does the carrier fetch the next slide.

Each slide carries eight wings of four categories (two per category, one colour and venation
each), in four camera fields of two wings.

| File | Purpose |
|---|---|
| `wing_textures.py` | draws the four wing textures (`textures/`) |
| `slide_loader_anim.py` | builds the scene in Blender (bpy) and renders the frames (dark grid background) |
| `make_video.sh` | renders at 12 fps, interpolates to 24 fps, encodes the MP4 |

```bash
pip install bpy==5.2.3 pillow
python wing_textures.py textures      # textures/grid.png (floor grid) is included
./make_video.sh
python slide_loader_anim.py test 1280 720 10 12 20.0      # one test frame at t = 20 s
```

Units are centimetres. The tray, tower, track, camera bridge, LED and output platform follow the
team's Blender model; sizes are estimated from it, not measured.
