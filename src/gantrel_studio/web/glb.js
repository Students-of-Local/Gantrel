// Minimal glTF 2.0 binary (.glb) loader for plain engine/collision electronic component models.
// Zero external decoders: refuses GLBs with unsupported extensionsRequired and builds standard
// Three.js MeshStandardMaterial meshes with embedded JPEG/PNG/WebP PBR textures.
import * as THREE from "three";

const GLB_MAGIC = 0x46546c67; // "glTF"
const CHUNK_JSON = 0x4e4f534a; // "JSON"
const CHUNK_BIN = 0x004e4942; // "BIN\0"

const COMP_ARRAYS = {
  5120: Int8Array,
  5121: Uint8Array,
  5122: Int16Array,
  5123: Uint16Array,
  5125: Uint32Array,
  5126: Float32Array,
};
const TYPE_COUNTS = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };

function readAccessor(doc, bin, index) {
  const acc = doc.accessors?.[index];
  if (!acc) throw new Error(`missing accessor ${index}`);
  const Typed = COMP_ARRAYS[acc.componentType];
  const itemSize = TYPE_COUNTS[acc.type];
  if (!Typed || !itemSize) throw new Error(`unsupported accessor ${acc.type}/${acc.componentType}`);
  const bv = doc.bufferViews?.[acc.bufferView];
  if (!bv) throw new Error(`missing bufferView for accessor ${index}`);
  const bpe = Typed.BYTES_PER_ELEMENT;
  const byteOffset = (bv.byteOffset || 0) + (acc.byteOffset || 0);
  const stride = bv.byteStride || itemSize * bpe;
  const end = byteOffset + (acc.count > 0 ? (acc.count - 1) * stride + itemSize * bpe : 0);
  if (byteOffset < 0 || end > bin.byteLength) throw new Error(`accessor ${index} out of bounds`);

  if (stride === itemSize * bpe && (bin.byteOffset + byteOffset) % bpe === 0) {
    return { array: new Typed(bin.buffer, bin.byteOffset + byteOffset, acc.count * itemSize), itemSize, normalized: Boolean(acc.normalized) };
  }
  const out = new Typed(acc.count * itemSize);
  const view = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
  for (let i = 0; i < acc.count; i += 1) {
    const base = byteOffset + i * stride;
    for (let k = 0; k < itemSize; k += 1) {
      const off = base + k * bpe;
      if (acc.componentType === 5126) out[i * itemSize + k] = view.getFloat32(off, true);
      else if (acc.componentType === 5125) out[i * itemSize + k] = view.getUint32(off, true);
      else if (acc.componentType === 5123) out[i * itemSize + k] = view.getUint16(off, true);
      else if (acc.componentType === 5121) out[i * itemSize + k] = view.getUint8(off);
      else if (acc.componentType === 5122) out[i * itemSize + k] = view.getInt16(off, true);
      else out[i * itemSize + k] = view.getInt8(off);
    }
  }
  return { array: out, itemSize, normalized: Boolean(acc.normalized) };
}

async function decodeTextures(doc, bin) {
  const images = doc.images || [];
  const bitmaps = await Promise.all(
    images.map(async (img) => {
      if (img.bufferView == null) return null;
      const bv = doc.bufferViews?.[img.bufferView];
      if (!bv) return null;
      const start = bv.byteOffset || 0;
      const end = start + (bv.byteLength || 0);
      if (start < 0 || end > bin.byteLength) return null;
      const blob = new Blob([bin.subarray(start, end)], { type: img.mimeType || "image/jpeg" });
      try {
        return await createImageBitmap(blob);
      } catch {
        return null;
      }
    }),
  );
  return (doc.textures || []).map((tex) => {
    const bmp = tex.source != null ? bitmaps[tex.source] : null;
    if (!bmp) return null;
    const t = new THREE.Texture(bmp);
    t.flipY = false;
    t.wrapS = THREE.RepeatWrapping;
    t.wrapT = THREE.RepeatWrapping;
    t.needsUpdate = true;
    return t;
  });
}

function buildMaterials(doc, textures) {
  const fallback = new THREE.MeshStandardMaterial({ color: 0xb8bcc4, roughness: 0.45, metalness: 0.3 });
  const mats = (doc.materials || []).map((m) => {
    const pbr = m.pbrMetallicRoughness || {};
    const factor = pbr.baseColorFactor || [1, 1, 1, 1];
    const opts = {
      color: new THREE.Color().setRGB(factor[0], factor[1], factor[2], THREE.LinearSRGBColorSpace),
      metalness: pbr.metallicFactor ?? 1.0,
      roughness: pbr.roughnessFactor ?? 1.0,
      side: m.doubleSided ? THREE.DoubleSide : THREE.FrontSide,
    };
    if (factor[3] != null && factor[3] < 1) {
      opts.transparent = true;
      opts.opacity = factor[3];
    }
    const baseTex = pbr.baseColorTexture?.index != null ? textures[pbr.baseColorTexture.index] : null;
    if (baseTex) {
      baseTex.colorSpace = THREE.SRGBColorSpace;
      opts.map = baseTex;
    }
    const mrTex = pbr.metallicRoughnessTexture?.index != null ? textures[pbr.metallicRoughnessTexture.index] : null;
    if (mrTex) {
      opts.roughnessMap = mrTex;
      opts.metalnessMap = mrTex;
    }
    const normTex = m.normalTexture?.index != null ? textures[m.normalTexture.index] : null;
    if (normTex) {
      opts.normalMap = normTex;
      if (typeof m.normalTexture.scale === "number") {
        opts.normalScale = new THREE.Vector2(m.normalTexture.scale, m.normalTexture.scale);
      }
    }
    return new THREE.MeshStandardMaterial(opts);
  });
  return { mats, fallback };
}

export async function parseGlb(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength < 20 || view.getUint32(0, true) !== GLB_MAGIC || view.getUint32(4, true) !== 2) {
    throw new Error("invalid glTF 2.0 GLB header");
  }
  let offset = 12;
  let doc = null;
  let bin = new Uint8Array(0);
  while (offset + 8 <= buffer.byteLength) {
    const len = view.getUint32(offset, true);
    const type = view.getUint32(offset + 4, true);
    offset += 8;
    if (offset + len > buffer.byteLength) throw new Error("truncated GLB chunk");
    if (type === CHUNK_JSON) doc = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, offset, len)));
    else if (type === CHUNK_BIN) bin = new Uint8Array(buffer, offset, len);
    offset += len;
  }
  if (!doc) throw new Error("missing GLB JSON chunk");
  if ((doc.extensionsRequired || []).length > 0) {
    throw new Error(`unsupported glTF extensions: ${doc.extensionsRequired.join(", ")}`);
  }

  const textures = await decodeTextures(doc, bin);
  const { mats, fallback } = buildMaterials(doc, textures);
  const root = new THREE.Group();

  const buildNode = (idx, visiting = new Set()) => {
    const def = doc.nodes?.[idx];
    if (!def || visiting.has(idx)) return new THREE.Group();
    visiting.add(idx);
    const obj = new THREE.Group();
    if (def.name) obj.name = def.name;
    if (Array.isArray(def.matrix) && def.matrix.length === 16) {
      obj.applyMatrix4(new THREE.Matrix4().fromArray(def.matrix));
    } else {
      if (Array.isArray(def.translation)) obj.position.fromArray(def.translation);
      if (Array.isArray(def.rotation)) obj.quaternion.fromArray(def.rotation);
      if (Array.isArray(def.scale)) obj.scale.fromArray(def.scale);
    }
    if (def.mesh != null) {
      const mdef = doc.meshes?.[def.mesh];
      for (const prim of mdef?.primitives || []) {
        if (prim.mode != null && prim.mode !== 4) continue;
        const geom = new THREE.BufferGeometry();
        for (const [k, attrName] of [["POSITION", "position"], ["NORMAL", "normal"], ["TEXCOORD_0", "uv"]]) {
          if (prim.attributes?.[k] != null) {
            const { array, itemSize, normalized } = readAccessor(doc, bin, prim.attributes[k]);
            geom.setAttribute(attrName, new THREE.BufferAttribute(array, itemSize, normalized));
          }
        }
        if (prim.indices != null) {
          const { array } = readAccessor(doc, bin, prim.indices);
          geom.setIndex(new THREE.BufferAttribute(array, 1));
        }
        if (!geom.getAttribute("normal")) geom.computeVertexNormals();
        const mesh = new THREE.Mesh(geom, prim.material != null ? mats[prim.material] || fallback : fallback);
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        obj.add(mesh);
      }
    }
    for (const child of def.children || []) obj.add(buildNode(child, visiting));
    visiting.delete(idx);
    return obj;
  };

  const sceneDef = doc.scenes?.[doc.scene ?? 0];
  const roots = sceneDef?.nodes || (doc.nodes || []).map((_, i) => i);
  for (const idx of roots) root.add(buildNode(idx));
  return root;
}

export function disposeGroup(group) {
  const mats = new Set();
  const texs = new Set();
  group.traverse((obj) => {
    if (obj.geometry) obj.geometry.dispose();
    const list = Array.isArray(obj.material) ? obj.material : obj.material ? [obj.material] : [];
    for (const m of list) {
      mats.add(m);
      for (const k of ["map", "roughnessMap", "metalnessMap", "normalMap"]) {
        if (m[k]) texs.add(m[k]);
      }
    }
  });
  for (const t of texs) {
    if (t.image && typeof t.image.close === "function") t.image.close();
    t.dispose();
  }
  for (const m of mats) m.dispose();
}
