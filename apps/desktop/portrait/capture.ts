// Temporary dev page: renders Aya (Live2D Mao) large on a transparent canvas for the report portrait.
import * as PIXI from "pixi.js";
import { Live2DModel } from "pixi-live2d-display/cubism4";

(window as any).PIXI = PIXI;
const params = new URLSearchParams(location.search);
const W = Number(params.get("w") || 1600), H = Number(params.get("h") || 2000);
const app = new PIXI.Application({ width: W, height: H, backgroundAlpha: 0, antialias: true, resolution: 1,
  preserveDrawingBuffer: true } as any);
document.getElementById("host")!.appendChild(app.view as any);
const model = await Live2DModel.from("/live2d/mao/Mao.model3.json", { autoInteract: false, autoUpdate: true });
model.textures.forEach((t: any) => { t.baseTexture.anisotropicLevel = 16; t.baseTexture.mipmap = PIXI.MIPMAP_MODES.ON; });
app.stage.addChild(model as any);
model.anchor.set(0.5, 0);
(window as any).aya = {
  model, app,
  frame(zoom: number, offsetY: number, x = 0.5) {    // zoom: model height / canvas height
    model.scale.set((H * zoom) / (model.height / model.scale.y));
    model.x = W * x; model.y = H * offsetY;
  },
  expression(name: string) { return (model as any).expression(name); },
  motion(group: string, index: number) { return (model as any).motion(group, index, 3); },
  snap() { app.render(); return (app.view as HTMLCanvasElement).toDataURL("image/png"); },
  info() { return { w: model.width, h: model.height, sx: model.scale.x, groups: Object.keys((model as any).internalModel.settings.motions || {}) }; },
};
(window as any).ayaReady = true;
