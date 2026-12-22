# flsh

<!--![](blend/render2.png)-->

![](doc/side.png)

<!--![](doc/led_irl.png)-->

A flashlight with the brightness of 125 iphones.

Some features:

- 9x OSRAM GW PUSTA1.PM-PBQB-XX52-1-1050-R18 for ~5000 lm nominal.
- lights up a ~100x70m area quite well. Theoretical throw rating is probably 100-300m
- bespoke computational optics development pipeline to inform your choice of reflector
- XL6006 driver board designed to boost a 2x21700 pack up to the required 26v​@1.1A[^current]
- flsh is of course a hardware project rather than a commercial project. That being said, compared to top commercial flashlights, flsh is:
  - several times cheaper[^price]
  - double the wh[^wh]
  - less bulky[^bulk]
  - more efficient lm/w[^efficiency]
  - actively cooled while still maintaining ultra-quiet ~20dB operation! [^cooling]
- very impressive if you make one because it's kind of hard to make.
- ~~bom that's hard to reproduce exactly~~ ultimate configurability through alternative sourcing. Every flsh is unique!
- ~~worrying thermals/optical safety~~ wide variety of applications[^applications] including:
  - actual flashlight[^boostmode]
  - hand warmer
  - thing burner/vaporizer
  - paperweight
  - ongoing engineering project
  - person eyeball hurter
- you can show it to all of your friends!
- Open source 💖
  - Very hackable and very modular.

[^current]: I actually set the sense resistor to output just 1A. I found that this looks the same and strains the boost less.

[^applications]: see the safety section

[^price]: see the cost section for caveats and which models I compared.

[^wh]: Thanks to the 2x 5Ah 21700s. Most 5000lm flashlights have just one 18650 or 21700 inside.

[^bulk]: At the cost of an enclosure that's not very rugged. Printed PLA is several times lighter than aluminum.

[^efficiency]: 183 lm/w quoted on the LEDs before switching and optical losses. This is comparable to or better than most commercial CoBs.

[^boostmode]: Commercial flashlights of this lumen rating usually have a temporary boost mode that goes up to 5000lm. With flsh, the only mode is boost mode.

[^cooling]: Commercial flashlights of this lumen rating lack active cooling. I undervolt the fan so it's quieter.

I made this because I thought it would be pretty cool. Also I got to think about designing power circuitry. I looked at a lot of different ICs before settling on the XL6006. In the end, TI and Analog both were beaten out by Shanghai Xinlong Semiconductor Technology Co., Ltd, so there you go! While the XL6006 gets a bad rap on cheap aliexpress boost boards, the chip itself will work fine if you have a good inductor etc. And it only requires like five[^five] passives to work! I evaluated a lot of different designs, see [planning](planning/).[^webench]

[^five]: If we're being pedantic, I use nine and the minimum viable datasheet design uses seven.

[^webench]: I tried using TI Webench to do it for me. Apparently this is a classic beginner pitfall.

In terms of the LEDs, I pretty much went on to LCSC and clicked "sort high to low" on lumens.[^ledsourcing]

[^ledsourcing]: After running a comparative analysis, the 9x osram array actually _outperforms_ the cobs I found online that can be powered by the XL6006 by price/efficiency/total lumens.

You might be wondering why they are in series. This is to prevent thermal runaway, where one LED uses slightly more current, which causes it to get hotter, which causes it to hog current slightly more, etc in a positive feedback loop. You can use ballast resistors. I just wired them in series and accepted the steep boost ratio.

There is no PWM dimming. You can source and solder a different sense resistor to get a different brightness[^nonpwm]. Or, you know, add resistors in the power path. Over a minimum, less power into the boost will generally make the LEDs dimmer.

[^nonpwm]: This can be respun as the "Non-PWM Advantage™," [according to Acebeam](https://www.acebeam.com/thenon-pwmadvantagewhyacebeam-engineers-a-trueconstant-current-driver): "Let's be honest: building a non‑PWM driver is not the easy route. It costs more. It takes more board space. It demands precision components, sophisticated thermal design, and clever control logic ... But that’s exactly what we signed up for. We want to build something we’d be proud to put our name on ... We could have taken the cheaper, easier route. But we're engineers who believe that ... \[our flashlights\] had better be flawless. No flicker. No noise. No compromises. Just clean, reliable light" That is pretty bullshit marketing on Acebeam's end.

You could also power an alternative LED load with this just by changing the sense resistor. I'm not locking you in to the 9x OSRAM thing.

## How to use?

2x21700 to `VIN` / `GND` on the boost board, then `LED+` / `LED-` on the boost board to `VCC` / `GND` on the emitter board.

When the EN testpoint is pulled to gnd, the boost converter is disabled and iq is under 100ma. You can put a switch between EN and GND, but it's kind of superfluous given the switch in the high current path.

## Reproducibility

Okay, actually building this thing is fairly involved.

- Order the BOM. You can [combine JLC and LCSC orders](https://www.lcsc.com/help-center/notice/combine-lcsc-jlcpcb-orders) (Sean Chan method), and if you live in the US, this will save approximately five dollars while costing a week in shipping. Or, choose the shipping tier that aligns with your wallet and your deadlines.
- LED board must be an MCPCB. No other constraints on either board, but I think white soldermask is nice.
- You don't need a stencil for the led board, but you'll probably want one for the boost board. Get custom size > 100x100mm to save on shipping.
- Assemble the led + boost boards according to iBOM. LEDs are symmetrical except for a bump on one of the bottom pads, but datasheet will tell you which orientation works. The testpoint pairs on the eight outer LEDs help you verify this with a multimeter, since the internal reverse diode on each led gives you a ~0.3v drop. Using 5A-capable wires, route LED+ through H1 to VCC, and LED- through H2 to GND.
- Go to the onshape link shared in `CAD/README.md`
- Print the following parts:
  - "master sketch+led cover"
  - "boost cover"
  - "boost back cover"
  - "new tube"
  - "fan spacer"
  - "screw spacers"
- PLA should be fine, since I've designed it such that none of the PLA touches the parts that get hot. Choose the "0.08mm BBL@extra fine" slicer preset if you want more detail on the knurling. Enable outer brim on the screw spacers. Print the tube upside down with supports.
- Get eight m3 screws (4x35mm, 4x60mm) and 17 nuts. Put the boost front/back together, then put the screws in and add the nuts.
- Put thermal paste + heat sink together onto the LED board.
- Add nuts that the fan will sit on
  - add the fan spacer
  - add the fan diagonally
- Then put the heatsink upside down (my heatsink happened to have holes 52.266mm apart, I just had to enlarge them a little bit. You may have to drill your own holes.) so that the LEDs are facing up.
- Get your MIRELLA optic and remove the little spacer feet that add height with wire cutters. Tape it (preferably with kapton tape or electrical tape) directly to the LED board. The dies themselves will pretty much prevent it from sliding side-to-side. That being said, try not to bump the front into anything.
- Add the LED cover. You might need to snip it with wire cutters/enlarge the central hole so the MIRELLA fits under it.
- Add the final nuts. Here, the flexibility of PLA is a feature. The top cover should be slightly bent.
  - This holds down both the fan and the heatsink+emiter structure.
- You can solder an EN switch with thin wires between `TP5_EN1` and `GND` if you'd like, but it's not that convenient given the other switch.
- Solder an XT60 male to VIN/GND. Use the rectangular test pad closer to the XL6006 pin for VIN.
- XT60 female goes through a 5A+ capable switch before going to battery GND/VCC. Use thick wires. Electrical tape can hold your 2S battery "pack" together.
- Put the batteries in the tube! The thickness of the axial wire creates a friction fit. Pull the batteries out by pulling on the wire!
- Screw the tube to the other four holes offset by 45° on the boost front/back with the spacers. Nuts on the other side of course.
- Secure any wires that are too long with zip ties.
- Congratulations!
- SOPs:
  - Turn on:
    - Flip switch off, plug in XT60, utter verbal warning, flip switch on.
  - Turn off:
    - Flip switch off, unplug XT60.
  - Replace battery:
    - Unplug XT60, unscrew tube, pull on thick red wire, undo tape, replace battery, and reassemble.
  - Storage:
    - Unplug XT60
    - For long-term storage, take the batteries out and follow proper battery storage guidelines.
    - Ideally wrap in bubble wrap, especially to protect the reflector mounting
  - Clean emitters:
    - Unplug XT60, unscrew top nuts, untape optic, gently brush/scrape emitters with isopropanol until clean, wait for it to evaporate, and reassemble. Then, with XT60 still unplugged, test VIN/GND at a low current on the bench (say, 7.4V, 0.1A). Increase current with a cap of 0.5A until light comes out. Don't stare at the beam directly. Verify using a camera that all nine LEDs are indeed emitting. Then, reassemble fully.
  - Charging:
    - Unplug XT60, turn on switch, and attach bench leads to the battery-side XT60. Set bench to CV/CC 8.4V/2A (1A as what's technically recommended. 2.5A as the max if you're in a hurry) and leave it to charge until current drops under 250mA. Monitor continuously and stop if it gets hot.

## Schematics

[Interactive unified viewer](https://designer.ziroeda.com/gh/JBlitzar/flsh/tree/HEAD/PCB/flsh/flsh.kicad_pro?rw=0)[^wasm]

[^wasm]: It's true! They genuinely ported kicad to the browser.

### flsh boost

[View online](https://designer.ziroeda.com/gh/JBlitzar/flsh/tree/HEAD/PCB/flsh/flsh.kicad_pro?rw=0)

![](doc/flsh_boost_schematic.svg)

### flsh led

[View on KiCanvas](https://designer.ziroeda.com/gh/JBlitzar/flsh/tree/HEAD/PCB/flsh/flsh.kicad_pro?rw=0)

![](doc/flsh_led_schematic.svg)

## PCBs

### flsh boost

[View on KiCanvas](https://designer.ziroeda.com/gh/JBlitzar/flsh/tree/HEAD/PCB/flsh/flsh.kicad_pro?rw=0) | [View iBOM](https://htmlpreview.github.io/?https://github.com/JBlitzar/flsh/blob/main/PCB/flsh/bom/ibom.html) (or open `PCB/flsh/bom/ibom.html` locally)

<table>
  <tr>
    <td width="50%"><img src="doc/flsh_boost_pcb.svg" width="100%"></td>
    <td width="50%"><img src="doc/flsh_boost_3d_top.png" width="100%"></td>
  </tr>
</table>

### flsh led

[View on KiCanvas](https://designer.ziroeda.com/gh/JBlitzar/flsh/tree/HEAD/PCB/flsh/flsh.kicad_pro?rw=0)

<table>
  <tr>
    <td width="50%"><img src="doc/flsh_led_pcb.svg" width="100%"></td>
    <td width="50%"><img src="doc/flsh_led_3d_top.png" width="100%"></td>
  </tr>
</table>

## On safety / potential mods

It has come to my attention that 16W of light energy and 14W of heat energy are no joke! Don't put stuff super close to the emitters. The thermal management included is not optional! If you're going to use it to vaporize/burn stuff, don't do it from above or below because then gunk will get on the LEDs[^ledhealth] (you can clean it with isopropanol though)

[^ledhealth]: having gunk on the LEDs looks bad, smells bad, is bad for the LEDs, and reduces optical output

You probably shouldn't leave it running for more than a few minutes continuously. Or just turn it off when the heatsink gets too hot to touch.

You should really know what you're doing wrt the lithium batteries. If you're not experienced with them, either don't do this or go learn first.

Once again, practice standard liion safety measures.

This enclosure is not ruggedized. The electronics are exposed. It's pretty obvious, but it can't go in the rain. This is probably IP00 rated. It's also not drop-proof.

You could probably order a cheap 5A 2S BMS module and wire it up if you wanted for peace of mind. The user-facing topology I give to you is pretty simple.

Keep the XT60 disconnected when you store it.

Say a verbal warning before turning it on in front of others, and don't point it at anyone.

Have fun!

## Testimonials

Don't just take it from me! See what people are saying about flsh:

> this is fucking insane

> nicee

> YOOOO

> help

> Have you set anything on fire with it

> this is awesome, keep up the good work

> good golly

> WOW

> lol

> That's crazy / W project

> wait / that's actually a lot

> this is cool and definitely dangerous

> type of people you have a strange feeling that they'll become genuine villains someday

## Experimental computational optics

[reflector-sim](reflector-sim/) is as a small gpu-accelerated 3d monte-carlo raytracer for newton-hillclimbing custom reflector profiles.

The build uses a mirella optic today, but per the sim, we can do a lot better: an 80 mm custom wall scores ~4.5x mirella on soft throw (26 vs 5.7), so if you want more throw than the stock optic gives you, this is the tool that says how much is on the table and what the wall looks like. 80mm+ is kind of bulky and impractical to mount though.

What I did is I scraped all of the reflector listings off of digikey and mouser, selected some promising ones, mined the geometry from the datasheet PDF splines[^splines] to extract wall profiles, and then ran them through the very same raytracer to evaluate throw.

[^splines]: It was raster in some cases, but you get the point.

According to sim, the best off-the-shelf reflector is the Khatod [KCLP1859CR](https://www.digikey.com/en/products/detail/khatod-north-america-llc/KCLP1859CR/5805785), which is readily available on digikey for $7[^b2boptics]. It gets a gain coefficient of 20, which is indeed pretty close to 26. [ALISE-70-S](https://octopart.com/search?currency=USD&specs=0&full_query=C16903_ALISE-70-S+&q=C16903_ALISE-70-S&nq=C16903_ALISE-70-S&s=1&inference=1&query_type=MPN) is also a top contender (gain of 17) comparable to kclp available for purchase for just $2.65.

[^b2boptics]: Unlike its close runner-up, the BR07515-C1C-BV18, which can only be bought through OEM channels from 乔光Optosource. When I wrote to them, they responded, "Thanks for your enquiry. I am Yuki, sales of Optosource. We checked this item in our system was out of stock. Normally the MOQ for our reflector will be 500pcs. If the qty is under MOQ, there will be a high setup cost for it. / Is possible to use another similar 75mm reflector to instead of it? \[all sic of course\]" So I guess it's decided. Yuki from sales says that it's simultaneously out of stock and MOQ 500. Yuki was also right about the other thing in the end. It was possible, in the end, to use another similar reflector to instead of it.

![Far-field comparison of custom and commercial reflectors](reflector-sim/output/comparison/distribution3d.png)

## About cost

This is a ballpark, YMMV based on sourcing, promotions, discounts, flea market luck, and friend inventory.

## Overall BOM

| Item                                      | Link                                                                                      | Extended Cost | Notes                                              |
| ----------------------------------------- | ----------------------------------------------------------------------------------------- | ------------- | -------------------------------------------------- |
| 10x LEDs (MOQ)                            | https://www.lcsc.com/product-detail/C46046287.html                                        | 17.15         |                                                    |
| LED PCB                                   | N/A                                                                                       | 2.44          |                                                    |
| Boost components                          | N/A                                                                                       | 18            | See fabrication BOM and note                       |
| heat sink                                 | flea market                                                                               | 0             | See heatsink notes                                 |
| thermal paste                             | friend                                                                                    | 0             | Any will work.                                     |
| 2x matched 10A+ 21700                     | https://www.18650batterystore.com/products/eve-50e-21700-5000mah-15a-battery              | 8             |                                                    |
| MIRELLA optic                             | https://www.digikey.com/en/products/detail/ledil/F15558-MIRELLA-G2-S/7319518              | 4             | Huge caveat/update on optic sourcing in note above |
| XT60 male/female, thick wires, 5A+ switch | N/A                                                                                       | 0             | already own                                        |
| Fonsan DFB0412M fan                       | https://www.coolerguys.com/products/fonsan-delta-40x20mm-medium-speed-2-wire-fan-dfb0412m | 0             | friend                                             |
|                                           |                                                                                           |               |                                                    |
| Total                                     |                                                                                           | 50            |                                                    |

Look, it's under $50 !

That's actually under half the price that [most](https://www.acebeam.com/l35-tactical-flashlight-cree-xhp703-hi) [flashlight](https://www.fenixlighting.com/products/fenix-tk35ue-v2-flashlight) [stores](https://nitecorestore.com/products/nitecore-edc35-rechargeable-edc-flashlight) will quote you, and including the batteries while many flashlights don't come with batteries included.

### heatsink notes

generic 35 × 48 × 10 black anodized sink, 10 fins, two diagonal M3 holes 52.27 mm apart in solid end pads, no MPN. Any standard 35x35mm heat sink will work drop-in.

### boost components notes

MOQs eat the price. The cost of components per unit at 100pcs is $2.13

## Fabrication BOMs

### flsh boost

| Designator | Footprint                           | Quantity | Value                 | LCSC Part # |
| ---------- | ----------------------------------- | -------- | --------------------- | ----------- |
| C1         | C_2220_5750Metric                   | 1        | 47uF 35V              | C27840590   |
| C2         | CAP-SMD_BD10.0-L10.3-W10.3-FD       | 1        | 100uF 63V             | C53120969   |
| C3, C4     | C_1206_3216Metric                   | 2        | 1uF                   | C13832      |
| D1         | D_SMA                               | 1        | SS38                  | C64999      |
| DZ1        | D_SOD-123F                          | 1        | ZENER (BZT52C39, 39V) | C49023525   |
| L1         | IND-SMD_L13.8-W12.6_H6.5            | 1        | YSPI1365-470M (47uH)  | C497913     |
| R1         | R_1206_3216Metric                   | 1        | 2k                    | C133543     |
| RS1        | R_2512_6332Metric                   | 1        | JER2512F2R220 (0.22R) | C49164922   |
| U2         | TO-263-5_L10.2-W9.9-P1.70-LS14.4-TL | 1        | XL6006E1              | C73346      |

### flsh led

| Designator                                           | Footprint                                               | Quantity | Value                             | LCSC Part # |
| ---------------------------------------------------- | ------------------------------------------------------- | -------- | --------------------------------- | ----------- |
| LED1, LED2, LED3, LED4, LED5, LED6, LED7, LED8, LED9 | LED-SMD_3P-L3.7-W3.7_GW-PUSTA1.PM-NAPD-XX510-1-1050-R18 | 9        | GW PUSTA1.PM-PBQB-XX52-1-1050-R18 | C46046287   |

## Thanks

Thank you to all who supported me along the way, including giving design feedback, parts, advice, and encouragement. You know who you are. Thank you.

BOM generously funded by socratica.

## Disclaimers

see LICENSE. It's the CERN-OHL-S-2.0. This is presented "as is." Everything's at your own risk.

**Risk Group 2 photobiological hazard:**

CAUTION Possibly hazardous optical radiation emitted from this product. Do not stare at operating lamp. May be harmful to the eye.
