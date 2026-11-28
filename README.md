# Realistic Humans

Realistically proportioned **male and female player models** for Vintage Story, with detailed skin. Pick them in
character creation, under the **Realistic Humans** group.

![Male model](docs/male.png)
![Female model](docs/female.png)

## What's different from the seraph
- **Human proportions.** The body is about 7.4 heads tall instead of 6: longer legs and arms, a longer torso,
  broader shoulders on the male model and a defined waist and hips on the female one. Men stand about 1.84 m tall,
  women about 1.72 m (the size slider still works, from 90% to 110%).
- **Detailed skin.** Textures are painted at four times the vanilla resolution, with shading for the face (nose,
  lips, cheeks, eye sockets), collarbones, chest, stomach, back, knees, hands with knuckles and nails, and feet with
  toes and toenails.
- **12 natural skin tones**, from porcelain to ebony.
- **Linen underwear** that fits each body: briefs, shorts or a loin wrap for men; a two-piece, a leotard or shorts
  and a top for women.
- **Everything else you know:** all the vanilla hairstyles, beards, moustaches and hair colours, Player Model Lib's
  facial expressions and eye colours, plus a choice of **nose** and **ears**.

Clothes and armour reshape themselves to the new bodies (Player Model Lib does this), and every vanilla animation
works, as do animations from other mods.

## Requirements
- Vintage Story 1.22.0 or newer.
- [Player Model Lib](https://mods.vintagestory.at/playermodellib) (and the libraries it needs), on the server and
  on every client.

## Installing
Download the `.zip` and drop it, **still zipped**, into the `Mods` folder on the server and on every client
(on Windows: `%AppData%\VintagestoryData\Mods`), next to Player Model Lib.

To switch an existing character, use `/charsel` (if the server allows it) and choose a Realistic Humans model.

## Known limits
- Vintage Story models are made of boxes, so "realistic" means human proportions and detailed textures, not smooth
  3D bodies.
- The head keeps the vanilla size so every hairstyle, beard and face fits.

## Reporting problems
Found a bug or have an idea? Open an issue on the [GitHub page](https://github.com/pieman8072/realistic-humans/issues).
