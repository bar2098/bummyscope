// DISTORTION: resamples the finished mix.
uniform sampler2D u_src;

uniform int   u_dist_mode;
uniform float u_dist_amount, u_dist_radius, u_dist_speed;
uniform vec2  u_dist_bend;

vec3 distort(vec2 st) {
    if (u_dist_mode == 0) return texture(u_src, st).rgb;
    float t = u_time * u_dist_speed;
    st.x += u_dist_bend.x * 0.1 * sin(st.y * TAU * 2.0 + t * 3.0);
    st.y += u_dist_bend.y * 0.1 * sin(st.x * TAU * 2.0 + t * 3.0);
    vec2 p = st - 0.5;
    float r = length(p);
    if (u_dist_mode == 1) {                         // A: radial ripple
        vec2 dir = r > 0.0 ? p / r : vec2(0.0);
        st += dir * sin(r * (5.0 + u_dist_radius * 80.0) - t * 10.0) * u_dist_amount * 0.04;
    } else if (u_dist_mode == 2) {                  // B: swirl
        float k = smoothstep(u_dist_radius + 0.01, 0.0, r);
        st = 0.5 + rot2(p, u_dist_amount * 6.0 * k * k * (1.0 + 0.3 * sin(t * 2.0)));
    } else if (u_dist_mode >= 3 && u_dist_mode <= 5) {  // C-R/G/B: split one channel
        vec2 off = p * r * u_dist_radius * 0.6 + vec2(cos(t), sin(t)) * 0.01;
        off *= u_dist_amount * 0.25;
        vec3 c = texture(u_src, st).rgb;
        int ch = u_dist_mode - 3;
        c[ch] = texture(u_src, st + off)[ch];
        return c;
    } else {                                        // D: block glitch
        float rows = mix(3.0, 80.0, u_dist_radius);
        float row = floor(st.y * rows);
        float h = hash21(vec2(row, floor(t * 12.0)));
        if (h > 0.5) st.x += (hash11(row + floor(t * 12.0)) - 0.5) * u_dist_amount * 0.4;
    }
    return texture(u_src, fract(st)).rgb;
}

void main() {
    fragColor = vec4(distort(uv), 1.0);
}
