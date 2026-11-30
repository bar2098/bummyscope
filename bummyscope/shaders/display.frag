// CRT / DISPLAY: pixelation, phosphor rendering, blur, glow, barrel, AA and
// the RGB pixel mask. Renders at output resolution.
uniform sampler2D u_frame;
uniform vec2  u_src_res;
uniform float u_pixel_size, u_barrel, u_blur, u_glow, u_vignette;
uniform int   u_renderer, u_aa;
uniform int   u_pm_mode;
uniform vec3  u_pm_a, u_pm_b, u_pm_c;
uniform float u_pm_vol, u_pm_degrade, u_pm_size, u_pm_shift;
uniform float u_frame_n;

vec3 cell_sample(vec2 st) {
    vec2 coord = st * u_src_res / u_pixel_size;
    if (u_renderer == 1) {                        // Smooth: interpolate cell centers
        vec2 g = coord - 0.5;
        vec2 i = floor(g), f = fract(g);
        f = f * f * (3.0 - 2.0 * f);
        vec2 k = u_pixel_size / u_src_res;
        vec3 a = texture(u_frame, (i + vec2(0.5, 0.5)) * k).rgb;
        vec3 b = texture(u_frame, (i + vec2(1.5, 0.5)) * k).rgb;
        vec3 c = texture(u_frame, (i + vec2(0.5, 1.5)) * k).rgb;
        vec3 d = texture(u_frame, (i + vec2(1.5, 1.5)) * k).rgb;
        return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
    }
    vec3 c = texture(u_frame, (floor(coord) + 0.5) * u_pixel_size / u_src_res).rgb;
    if (u_renderer == 2) {                        // Texture: round phosphor dots
        float d = length(fract(coord) - 0.5);
        c *= smoothstep(0.6, 0.15, d) * 1.5;
    }
    return c;
}

vec3 shade(vec2 st) {
    vec3 c = cell_sample(st);
    if (u_blur > 0.0) {
        vec2 r = u_blur * 4.0 / u_src_res * max(u_pixel_size, 1.0);
        vec3 acc = c * 4.0;
        acc += cell_sample(st + vec2(r.x, 0)) * 2.0 + cell_sample(st - vec2(r.x, 0)) * 2.0;
        acc += cell_sample(st + vec2(0, r.y)) * 2.0 + cell_sample(st - vec2(0, r.y)) * 2.0;
        acc += cell_sample(st + r) + cell_sample(st - r);
        acc += cell_sample(st + vec2(r.x, -r.y)) + cell_sample(st - vec2(r.x, -r.y));
        c = acc / 16.0;
    }
    return c;
}

void main() {
    vec2 p = uv - 0.5;
    p *= 1.0 + u_barrel * dot(p, p) * 1.2;          // barrel (CRT curvature)
    p /= 1.0 + u_barrel * 0.3;
    vec2 st = p + 0.5;
    if (any(lessThan(st, vec2(0.0))) || any(greaterThan(st, vec2(1.0)))) {
        fragColor = vec4(0.0, 0.0, 0.0, 1.0);
        return;
    }
    vec3 c;
    if (u_aa == 1) {
        vec2 h = 0.25 / u_res;
        c = (shade(st + vec2(h.x, h.y)) + shade(st + vec2(-h.x, h.y))
           + shade(st + vec2(h.x, -h.y)) + shade(st - h)) * 0.25;
    } else {
        c = shade(st);
    }
    if (u_glow > 0.0) {
        vec3 g = vec3(0.0);
        for (int i = 0; i < 8; i++) {
            float a = float(i) * TAU / 8.0;
            g += textureLod(u_frame, st + vec2(cos(a), sin(a)) * 0.012, 3.0).rgb;
        }
        c += g / 8.0 * u_glow * 1.5;
    }
    if (u_pm_mode > 0) {
        // Shadow mask: columns of colored phosphor stripes, in OUTPUT pixels.
        float col = floor(gl_FragCoord.x / u_pm_size + u_pm_shift);
        float row = floor(gl_FragCoord.y / u_pm_size);
        vec3 m;
        int n = u_pm_mode;
        if (n == 1) m = u_pm_a;
        else if (n == 2) m = mod(col, 2.0) < 1.0 ? u_pm_a : u_pm_b;
        else if (n == 3) { float k = mod(col, 3.0); m = k < 1.0 ? u_pm_a : k < 2.0 ? u_pm_b : u_pm_c; }
        else if (n == 4) { float k = mod(col, 4.0); m = k < 1.0 ? u_pm_a : k < 2.0 ? u_pm_b : k < 3.0 ? u_pm_c : u_pm_b; }
        else {
            float k = hash21(vec2(col, row) + floor(u_frame_n * 0.25));
            m = k < 0.333 ? u_pm_a : k < 0.666 ? u_pm_b : u_pm_c;
        }
        // Mask stripes waste ~2/3 of the light, so boost to compensate.
        vec3 masked = c * m * (n == 1 ? 1.0 : 2.2);
        c = mix(c, masked, u_pm_vol);
        if (u_pm_degrade > 0.0) {
            float h = hash21(vec2(col, row) * 1.37 + u_frame_n);
            c *= step(u_pm_degrade * 0.7, h);
            c += (hash21(gl_FragCoord.xy + u_frame_n) - 0.5) * u_pm_degrade * 0.3;
        }
    }
    if (u_vignette > 0.0) c *= 1.0 - u_vignette * dot(p, p) * 2.5;
    fragColor = vec4(clamp(c, 0.0, 1.0), 1.0);
}
