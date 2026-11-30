// FIGURE: 2-D sprite engine. Frames live side by side in one atlas texture.
//   Sprite  - drawn once at its position and size
//   Pattern - repeated over the whole screen
//   Fractal - repeated recursively: where a tile is transparent, a tile half
//             the size shows through, several levels deep
// The alpha color (within Alpha Threshold) is transparent.

uniform sampler2D u_atlas;
uniform int   u_mode, u_frame, u_nframes;
uniform vec2  u_fsize;       // frame size in pixels
uniform vec2  u_pos;         // center, -1..1
uniform float u_size;        // height as a fraction of the screen
uniform vec3  u_alpha_rgb;
uniform float u_threshold;

vec4 sample_sprite(vec2 q) {  // q in [0,1)^2, top-left origin
    vec2 st = vec2((float(u_frame) + q.x) / float(u_nframes), q.y);
    vec3 c = texture(u_atlas, st).rgb;
    float a = distance(c, u_alpha_rgb) <= u_threshold * 1.732 + 1e-3 ? 0.0 : 1.0;
    return vec4(c, a);
}

void main() {
    float aspect = u_res.x / u_res.y;
    vec2 p = (uv - 0.5) * vec2(aspect, 1.0) * 2.0;     // screen, y up
    vec2 c = u_pos * vec2(aspect, 1.0);
    float sa = u_fsize.x / u_fsize.y;
    vec2 ext = vec2(u_size * sa, u_size) * 2.0;        // sprite extent in screen units
    vec2 q = (p - c) / ext + 0.5;
    q.y = 1.0 - q.y;                                    // atlas rows are top-first
    vec4 outc = vec4(0.0);
    if (u_mode == 0) {
        if (all(greaterThanEqual(q, vec2(0.0))) && all(lessThan(q, vec2(1.0)))) outc = sample_sprite(q);
    } else if (u_mode == 1) {
        outc = sample_sprite(fract(q));
    } else {
        vec2 qq = q;
        for (int lvl = 0; lvl < 6; lvl++) {
            outc = sample_sprite(fract(qq));
            if (outc.a > 0.5) break;
            qq = qq * 2.0 + 0.5;
        }
    }
    fragColor = outc;
}
