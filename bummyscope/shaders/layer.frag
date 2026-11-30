// LAYER: any RGBA source (video, Arabesque, Figure) -> geometry -> key -> color.
// Output is RGBA (straight alpha) consumed by composite.frag.

uniform sampler2D u_src;      // latest decoded frame (BGR swizzled to RGB on upload)
uniform sampler2D u_hist;     // this layer's previous output (for Flood)
uniform float u_src_aspect;   // source width / height
uniform float u_dst_aspect;

uniform vec2  u_pos;
uniform float u_scale, u_rotate;
uniform int   u_bend, u_shape, u_heavy;
uniform vec2  u_bendamt;      // horizontal, vertical bend
uniform float u_xmirror, u_ymirror;
uniform int   u_xmirror_side, u_ymirror_side;

uniform int   u_key_mode;     // 0 off, 1 luma, 2 chroma, 3 hsv
uniform vec3  u_key_hsv;
uniform float u_key_thresh, u_key_soft, u_key_spill;
uniform int   u_key_invert;

uniform float u_hue, u_sat, u_bright, u_contrast;
uniform int   u_flood;
uniform int   u_flip;         // 1 = top-first rows (video frames)

vec2 bend_geometry(vec2 p) {
    if (u_bend == 0) return p;
    float k = u_heavy == 1 ? 3.0 : 1.0;
    vec2 b = u_bendamt * k;
    float r2 = dot(p, p);
    if (u_shape == 0) {                         // Square: parabolic edge bend
        return p + vec2(b.x * p.y * p.y, b.y * p.x * p.x) * 0.5;
    } else if (u_shape == 1) {                  // Lens: barrel/pincushion per axis
        return p * (1.0 + b * r2 * 0.5);
    } else if (u_shape == 2) {                  // Sphere: wrap onto a ball
        float r = sqrt(r2);
        float s = mix(1.0, (r > 0.0 ? asin(clamp(r, 0.0, 1.0)) / r : 1.0), clamp(length(b), 0.0, 1.0));
        return r > 1.0 && length(b) > 0.01 ? vec2(10.0) : p * s;
    }
    return rot2(p, (b.x + b.y) * (1.0 - clamp(sqrt(r2), 0.0, 1.0)) * PI);  // Twist
}

float mirror1(float u, float axis, int side) {
    if (axis <= 0.0) return u;
    // side 0 keeps the left/top half and reflects it across `axis`
    if (side == 0) return u > axis ? 2.0 * axis - u : u;
    return u < axis ? 2.0 * axis - u : u;
}

float key_alpha(vec3 c) {
    if (u_key_mode == 0) return 1.0;
    float d;
    if (u_key_mode == 1) {
        // Luma key: keep pixels brighter than the threshold.
        d = dot(c, vec3(0.2126, 0.7152, 0.0722));
    } else if (u_key_mode == 2) {
        // Chroma key: distance in the CbCr plane (brightness-independent),
        // how broadcast keyers work.
        vec3 k = hsv2rgb(u_key_hsv);
        mat3 toYCC = mat3(0.299, -0.1687, 0.5, 0.587, -0.3313, -0.4187, 0.114, 0.5, -0.0813);
        d = distance((toYCC * c).yz, (toYCC * k).yz) * 2.0;
    } else {
        // HSV key: weighted distance with circular hue.
        vec3 h = rgb2hsv(c);
        float dh = abs(h.x - u_key_hsv.x);
        dh = min(dh, 1.0 - dh) * 2.0;
        d = length(vec3(dh * 2.0 * h.y, (h.y - u_key_hsv.y), (h.z - u_key_hsv.z) * 0.5)) * 0.7;
    }
    float a = smoothstep(u_key_thresh, u_key_thresh + u_key_soft + 1e-4, d);
    return u_key_invert == 1 ? 1.0 - a : a;
}

void main() {
    vec2 p = uv * 2.0 - 1.0;
    p.x *= u_dst_aspect;
    p = rot2(p - u_pos * vec2(u_dst_aspect, 1.0), -u_rotate * PI) / u_scale;
    p = bend_geometry(p);
    p.x /= u_src_aspect;                  // fit source height to screen height
    vec2 s = p * 0.5 + 0.5;
    s.x = mirror1(s.x, u_xmirror, u_xmirror_side);
    // mirror in top-first image space; video rows are top-first, GL-rendered parts bottom-first
    float ty = mirror1(1.0 - s.y, u_ymirror, u_ymirror_side);
    s.y = u_flip == 1 ? ty : 1.0 - ty;
    bool inside = all(greaterThanEqual(s, vec2(0.0))) && all(lessThanEqual(s, vec2(1.0)));

    vec4 src = texture(u_src, s);   // video frames have alpha 1; Arabesque/Figure carry coverage
    vec3 c = src.rgb;
    float a = inside ? key_alpha(c) * src.a : 0.0;

    if (u_key_mode == 2 && u_key_spill > 0.0) {
        // Spill suppression: pull the key hue out of edge pixels.
        vec3 k = hsv2rgb(u_key_hsv);
        int ch = k.g >= k.r && k.g >= k.b ? 1 : (k.b >= k.r ? 2 : 0);
        float other = ch == 1 ? max(c.r, c.b) : (ch == 2 ? max(c.r, c.g) : max(c.g, c.b));
        c[ch] = mix(c[ch], min(c[ch], other), u_key_spill);
    }

    c = hue_shift(c, u_hue);
    float l = dot(c, vec3(0.299, 0.587, 0.114));
    c = mix(vec3(l), c, u_sat);
    c = (c - 0.5) * u_contrast + 0.5;
    c = clamp(c * u_bright, 0.0, 1.0);

    vec4 outc = vec4(c, a);
    if (u_flood == 1) {
        // Flood: keyed-out areas keep whatever was there last frame, so moving
        // subjects smear/paint across the screen.
        vec4 prev = texture(u_hist, uv);
        outc = mix(prev, outc, a);
        outc.a = max(prev.a, a);
    }
    fragColor = outc;
}
