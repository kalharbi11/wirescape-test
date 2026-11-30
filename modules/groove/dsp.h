// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#ifdef emit
// Qt and cppcheck may define emit as a macro; restore the caller's definition.
#pragma push_macro("emit")
#undef emit
#define GROOVE_RESTORE_EMIT
#endif
#include "config.h"
#include "data.h"
#include "wirescape_sdk.h"
#include <array>
#include <cstdint>

namespace groove {
struct Sequencer {
    static constexpr ws::Info info{"sequencing.groove", "Groove", 2};
    static constexpr std::array data_slots{ws::data_slot<LivePattern>("pattern", "Live pattern", live_pattern_fields)};
    // New inputs append without changing any existing output or parameter slot.
    static constexpr std::array inputs{ws::port("clock", "Clock", WS2_TRIGGER, WS2_FIRST),
                                       ws::port("run", "Run", WS2_GATE, WS2_FIRST),
                                       ws::port("reset", "Reset", WS2_TRIGGER, WS2_FIRST)};
    // S0 t1 slots are permanent. t3/t4 slots are reserved but not declared.
    static constexpr std::array outputs{
        ws::port("t1_pitch", "T1 Pitch", WS2_PITCH),
        ws::port("t1_gate", "T1 Gate", WS2_GATE),
        ws::port("t1_mod1", "T1 Mod 1", WS2_CV_BI),
        ws::port("t1_mod2", "T1 Mod 2", WS2_CV_BI),
        ws::port("t1_notes", "T1 Notes", WS2_EV_NOTES, WS2_POLY, 0, nullptr, WS2_EVENT),
        ws::port("t2_pitch", "T2 Pitch", WS2_PITCH),
        ws::port("t2_gate", "T2 Gate", WS2_GATE),
        ws::port("t2_mod1", "T2 Mod 1", WS2_CV_BI),
        ws::port("t2_mod2", "T2 Mod 2", WS2_CV_BI),
        ws::port("t2_notes", "T2 Notes", WS2_EV_NOTES, WS2_POLY, 0, nullptr, WS2_EVENT),
        ws::port("t1_pos", "T1 Position", WS2_CV_BI),
        ws::port("t2_pos", "T2 Position", WS2_CV_BI),
        ws::port("t1_loop_lo", "T1 Loop Low", WS2_CV_BI),
        ws::port("t2_loop_lo", "T2 Loop Low", WS2_CV_BI),
        ws::port("t1_fired", "T1 Fired", WS2_GATE),
        ws::port("t2_fired", "T2 Fired", WS2_GATE),
        ws::port("t1_loop_hi", "T1 Loop High", WS2_CV_BI),
        ws::port("t2_loop_hi", "T2 Loop High", WS2_CV_BI)};
    // All controls are rising-edge requests, including the published S0 run ID.
    static constexpr std::array params{
        ws::param("run", "Start", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 0, 4, 1),
        ws::param("stop", "Stop", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 1, 4, 1),
        ws::param("reset", "Reset", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 2, 4, 1),
        ws::param("mute", "Mute", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 3, 4, 1),
        ws::param("t1_run", "T1 Start", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 4, 4, 1),
        ws::param("t1_stop", "T1 Stop", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 5, 4, 1),
        ws::param("t1_mute", "T1 Mute", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 6, 4, 1),
        ws::param("t2_run", "T2 Start", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 7, 4, 1),
        ws::param("t2_stop", "T2 Stop", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 8, 4, 1),
        ws::param("t2_mute", "T2 Mute", 0, 1, 0, "", WS2_STEPPED | WS2_AUTOMATABLE | WS2_MODULATABLE, WS2_LINEAR, 9, 4, 1)};
    static constexpr uint32_t kTracks = 2, kSteps = 64, kClock = 512, kParams = 10;
    struct NoteState {
        bool on = false;
        int32_t id = 0, key = 60;
    };
    // Five fixed sounding and pending slots. The summary flag also covers a
    // partially accepted chord whose root was refused by the event sink.
    struct Voices {
        bool on = false;
        std::array<NoteState, 5> notes{};
    };
    struct Player {
        bool armed = true, muted = false, playing = false, enter = false, stop = false;
        Voices sounding{}, pending{};
        float pitch = 0.f, mod1 = 0.f, mod2 = 0.f;
        uint32_t loop = 1;
        uint32_t rng = 1;
        bool fired = false;
        bool skipped_cond = false; // Only failed v2 note conditions propagate to following ties.
        double gate_age = 0., gate_cutoff = 0.;
        bool short_gate = false;
    };

    Config pattern{}; // legacy construction-time fallback, never copies the borrowed block
    uint32_t live_serial = 0, live_tempo = TempoInternal;
    bool live_valid = false;
    inline static constexpr Step empty_step{};
    std::array<Player, kTracks> players{};
    std::array<bool, kParams> observed{}, control_high{};
    std::array<bool, kTracks> mod1_active{}, mod2_active{};
    double samples_per_step = 6000., internal_samples_per_step = 6000., phase = 0.;
    ws::Schmitt clock_schmitt, run_schmitt, reset_schmitt;
    bool clock_high = false, run_high = false, reset_high = false;
    bool clock_connected = false, run_connected = false, reset_connected = false;
    bool clock_seen = false, run_start_pending = false;
    uint64_t clock_samples = 0;
    // Host tempo source: last host sixteenth seen while the host played (0008 decision 6).
    int64_t host_sixteenth = 0;
    bool host_seen = false, host_was_playing = false;
    uint32_t step = 0;
    std::array<uint32_t, kTracks> step_t{};
    uint32_t rng_seed = 1;
    bool running = false, stop_queued = false, muted = false, reset_wait = false;
    int32_t next_id = 1;
    // A146: frames since the STOP edge that queued the stop, as of the start of the current block
    // (negative inside the block that queued it). Advanced once per block, not per frame.
    int64_t stop_age = 0;
    static constexpr double kDoubleStopSeconds = 0.4; // second STOP within this window stops now

    bool prepare(const ws::Setup &s) {
        if (!decode(s.config.data, s.config.bytes, pattern)) return false;
        internal_samples_per_step = samples_per_step = s.sample_rate() * 15. / pattern.bpm;
        // The quiescent adapter carries the graph's stable numeric instance ID.
        // Mixing the optional host seed adds repeatability without pointer or clock entropy.
        rng_seed = pattern.instance_seed ^ static_cast<uint32_t>(s.config.seed) ^
                   static_cast<uint32_t>(s.config.seed >> 32u);
        for (uint32_t t = 0; t < kTracks; ++t) {
            mod1_active[t] = mod2_active[t] = false;
            for (uint32_t i = 0; i < pattern.tracks[t].length && t < pattern.track_count; ++i) {
                mod1_active[t] |= pattern.tracks[t].steps[i].mod1 != 0.f;
                mod2_active[t] |= pattern.tracks[t].steps[i].mod2 != 0.f;
            }
        }
        reset();
        return true;
    }

    void reset() {
        // Host choke handles active notes. reset() cannot emit.
        live_serial = 0;
        live_valid = false;
        live_tempo = pattern.tempo_source;
        players = {};
        for (uint32_t t = 0; t < kTracks; ++t) {
            players[t].armed = t < pattern.track_count && pattern.tracks[t].armed != 0;
            players[t].muted = t < pattern.track_count && pattern.tracks[t].mute != 0;
        }
        for (uint32_t t = 0; t < kTracks; ++t) players[t].rng = seed_for(t);
        observed.fill(false);
        control_high.fill(false);
        step_t.fill(0);
        running = stop_queued = muted = reset_wait = false;
        phase = 0.;
        step = 0;
        next_id = 1;
        stop_age = 0;
        clock_schmitt.reset();
        run_schmitt.reset();
        reset_schmitt.reset();
        clock_high = run_high = reset_high = false;
        clock_connected = run_connected = reset_connected = false;
        clock_seen = run_start_pending = false;
        clock_samples = 0;
        host_sixteenth = 0;
        host_seen = host_was_playing = false;
    }

    // Quiescent module-state envelope; never part of authored config JSON.
    // State v1 predates native per-track loop/RNG persistence.
    int save_state(ws::Writer writer) const {
        if (!writer.u32(2)) return WS2_CAPACITY;
        for (const auto &p : players)
            if (!writer.u32(p.loop) || !writer.u32(p.rng)) return WS2_CAPACITY;
        return WS2_OK;
    }
    int load_state(ws::Reader reader) {
        uint32_t version = 0;
        if (!reader.u32(version)) return WS2_INVALID;
        if (version == 1) {
            for (uint32_t t = 0; t < kTracks; ++t) {
                players[t].loop = 1;
                players[t].rng = seed_for(t);
            }
            return WS2_OK;
        }
        if (version != 2) return WS2_INVALID;
        std::array<uint32_t, kTracks> loops{}, rngs{};
        for (uint32_t t = 0; t < kTracks; ++t)
            if (!reader.u32(loops[t]) || !reader.u32(rngs[t]) ||
                loops[t] == 0 || rngs[t] == 0) return WS2_INVALID;
        for (uint32_t t = 0; t < kTracks; ++t) {
            players[t].loop = loops[t];
            players[t].rng = rngs[t];
        }
        return WS2_OK;
    }

    uint32_t seed_for(uint32_t track) const {
        uint32_t x = rng_seed ^ (0x9e3779b9u * (track + 1u));
        x ^= x >> 16u; x *= 0x7feb352du;
        x ^= x >> 15u; x *= 0x846ca68bu;
        x ^= x >> 16u;
        return x ? x : 1u; // xorshift32 cannot start at zero.
    }
    static uint32_t next_random(uint32_t &state) {
        state ^= state << 13u;
        state ^= state >> 17u;
        state ^= state << 5u;
        return state;
    }
    bool condition_passes(const Step &row, Player &player) {
        switch (row.cond_type) {
        case Always: return true;
        case Chance: {
            const uint32_t sample = next_random(player.rng);
            return static_cast<uint64_t>(sample) * 100u <
                   static_cast<uint64_t>(row.cond_a) * (uint64_t{1} << 32);
        }
        case AB: return (player.loop - 1u) % row.cond_b == row.cond_a - 1u;
        case First: return player.loop == 1u;
        case NotFirst: return player.loop != 1u;
        default: return false; // validated on the control thread.
        }
    }
    uint32_t track_length(uint32_t t, const LivePattern *data) const noexcept {
        return data ? (t == 0 ? data->length_1 : data->length_2) : pattern.tracks[t].length;
    }
    const Step &row_at(uint32_t t, uint32_t i, const LivePattern *data) const noexcept {
        if (!data) return pattern.tracks[t].steps[i];
        if (t == 0) return i < data->count_1 ? data->steps_1[i] : empty_step;
        return i < data->count_2 ? data->steps_2[i] : empty_step;
    }
    uint32_t master_steps(const LivePattern *data = nullptr) const {
        uint32_t longest = 0;
        for (uint32_t t = 0; t < pattern.track_count; ++t) {
            const auto &player = players[t];
            if (player.playing || player.enter || player.armed)
                if (track_length(t, data) * pattern.tracks[t].div > longest)
                    longest = track_length(t, data) * pattern.tracks[t].div;
        }
        // A running transport with all tracks disarmed must still have a defined cycle.
        if (!longest)
            for (uint32_t t = 0; t < pattern.track_count; ++t)
                if (track_length(t, data) * pattern.tracks[t].div > longest)
                    longest = track_length(t, data) * pattern.tracks[t].div;
        return longest;
    }
    double gate_duration(uint32_t track, uint32_t note_step, bool &short_gate,
                         const LivePattern *data = nullptr) const {
        const auto &pattern_track = pattern.tracks[track];
        const auto length = track_length(track, data);
        uint32_t last_gate = row_at(track, note_step, data).gate_q;
        uint32_t ties = 0;
        for (uint32_t next = (note_step + 1u) % length;
             ties + 1u < length && row_at(track, next, data).kind == Tie;
             next = (next + 1u) % length) {
            ++ties;
            last_gate = row_at(track, next, data).gate_q;
        }
        short_gate = last_gate < 4; // Full-length gates use the legacy boundary release.
        return samples_per_step * pattern_track.div * (static_cast<double>(ties) + last_gate / 4.);
    }

    // NOLINTNEXTLINE(bugprone-easily-swappable-parameters): type and sample offset are distinct concepts.
    bool emit(ws::Block &b, uint32_t t, uint32_t type, uint32_t i, NoteState n, float velocity) {
        ws2_event e{};
        e.struct_size = sizeof(e);
        e.type = type;
        e.offset = i;
        e.port = 4 + t * 5;
        e.note_id = n.id;
        e.channel = 0;
        e.key = n.key;
        e.value = velocity;
        return b.emit(e.port, e);
    }
    // Bounded collision avoidance: at most twenty voices can be live/pending
    // across the two tracks, even after repeated refused NOTE_OFFs.
    int32_t unused_note_id() {
        for (uint32_t attempt = 0; attempt <= kTracks * 10; ++attempt) {
            bool used = false;
            for (const auto &p : players) {
                for (const auto &voice : p.sounding.notes) used |= voice.on && voice.id == next_id;
                for (const auto &voice : p.pending.notes) used |= voice.on && voice.id == next_id;
            }
            if (!used) return next_id;
            next_id = next_id == 0x7fffffff ? 1 : next_id + 1;
        }
        return -1; // Cannot occur with the fixed number of occupied slots.
    }
    bool flush(ws::Block &b, uint32_t t, uint32_t i) {
        auto &pending = players[t].pending;
        if (!pending.on) return true;
        bool complete = true;
        for (auto &voice : pending.notes) {
            if (!voice.on) continue;
            if (emit(b, t, WS2_NOTE_OFF, i, voice, 0.f)) voice = {};
            else complete = false;
        }
        pending.on = !complete;
        return complete;
    }
    void release(ws::Block &b, uint32_t t, uint32_t i) {
        auto &p = players[t];
        if (p.sounding.on) {
            // Pending releases block every new attack, so this move cannot
            // overwrite an existing refused OFF.
            p.pending = p.sounding;
            p.sounding = {};
        }
        flush(b, t, i);
    }
    void release_all(ws::Block &b, uint32_t i) {
        for (uint32_t t = 0; t < kTracks; ++t) release(b, t, i);
    }
    bool effective_mute(uint32_t t) const { return muted || players[t].muted; }

    void release_step(ws::Block &b, uint32_t t, uint32_t i, const LivePattern *data = nullptr) {
        const auto &p = players[t];
        if (!p.playing || effective_mute(t)) return;
        const auto &row = row_at(t, step_t[t], data);
        if (row.kind != Tie || !p.sounding.on) release(b, t, i);
    }
    void trigger(ws::Block &b, uint32_t t, uint32_t i, const LivePattern *data = nullptr) {
        auto &p = players[t];
        const auto &row = row_at(t, step_t[t], data);
        const bool continued = p.fired && p.sounding.on;
        p.fired = false;
        if (!p.playing) { p.skipped_cond = false; return; }
        if (row.kind == Note && row.velocity > 0.f) {
            p.fired = condition_passes(row, p);
            p.skipped_cond = !p.fired;
            if (!p.fired) {
                // A failed condition acts as a rest for notes/ties, not for the
                // stepped CV modulation: the skipped trig still updates both mods.
                p.mod1 = row.mod1;
                p.mod2 = row.mod2;
                return;
            }
        } else if (row.kind == Tie) {
            p.fired = continued;
            if (p.skipped_cond) {
                // A rejected note's following ties are rests for notes but
                // still update their authored modulation values.
                p.mod1 = row.mod1;
                p.mod2 = row.mod2;
            }
        } else p.skipped_cond = false;
        if (effective_mute(t)) return;
        if (row.kind == Tie && p.sounding.on) return;
        if (row.kind != Note || row.velocity <= 0.f || !p.fired || !flush(b, t, i)) return;
        // Each attempt is independent: store only accepted voices. Their ONs
        // share the exact sample offset and the authored root-first order.
        for (uint32_t k = 0; k < row.key_count; ++k) {
            const int32_t id = unused_note_id();
            if (id < 0) break;
            const NoteState note{true, id, row.keys[k]};
            if (!emit(b, t, WS2_NOTE_ON, i, note, row.velocity)) continue;
            p.sounding.notes[k] = note;
            p.sounding.on = true;
            next_id = next_id == 0x7fffffff ? 1 : next_id + 1;
        }
        if (p.sounding.on) {
            p.gate_age = 0.;
            p.gate_cutoff = gate_duration(t, step_t[t], p.short_gate, data);
            p.pitch = static_cast<float>(row.key - 60) / 12.f;
            p.mod1 = row.mod1;
            p.mod2 = row.mod2;
        }
    }

    void trigger_all(ws::Block &b, uint32_t i, const LivePattern *data = nullptr) {
        // Release every stepping track before any track attacks. Non-stepping
        // tracks retain gate, modulation and fired telemetry unchanged.
        for (uint32_t t = 0; t < kTracks; ++t)
            if (step % pattern.tracks[t].div == 0) release_step(b, t, i, data);
        for (uint32_t t = 0; t < kTracks; ++t)
            if (step % pattern.tracks[t].div == 0) trigger(b, t, i, data);
    }
    // A119: the caller hoists each parameter's channel handle out of the frame loop.
    bool edge(const ws::Channel &control, uint32_t p, uint32_t i) {
        const bool high = control[i] > 0.5f;
        const bool rise = observed[p] && high && !control_high[p];
        observed[p] = true;
        control_high[p] = high;
        return rise;
    }
    // One sixteenth-note tick. Track wraps are independent, while global STOP
    // waits for the longest armed/running track to realign with the master.
    void boundary(ws::Block &b, uint32_t i, const LivePattern *data = nullptr) {
        // Sixteenths since Start. Every approved length * divisor divides 512.
        // Non-stepping tracks retain their own current step and loop counter.
        step = (step + 1u) % kClock;
        for (uint32_t t = 0; t < kTracks; ++t) {
            const auto &track = pattern.tracks[t];
            if (step % track.div != 0) continue;
            step_t[t] = (step / track.div) % track_length(t, data);
            auto &p = players[t];
            if (p.playing && step_t[t] == 0) ++p.loop;
        }
        if (step % master_steps(data) == 0 && stop_queued) {
            release_all(b, i);
            running = stop_queued = reset_wait = false;
            for (auto &p : players) {
                p.playing = p.enter = p.stop = p.fired = p.skipped_cond = false;
            }
            return; // No step-1 NOTE_ON after the completed global STOP.
        }
        for (uint32_t t = 0; t < kTracks; ++t) {
            auto &p = players[t];
            if (p.stop && step % (track_length(t, data) * pattern.tracks[t].div) == 0) {
                release(b, t, i);
                p.playing = p.armed = p.stop = p.enter = p.fired = p.skipped_cond = false;
            } else if (p.enter && (pattern.authored_version == 1 ? step % 32u == 0 : step % 16u == 0)) {
                p.playing = true;
                p.enter = false;
                p.loop = 1;
                p.rng = seed_for(t);
            }
        }
    }
    void start_transport(ws::Block &b, uint32_t i, const LivePattern *data = nullptr) {
        running = true;
        stop_queued = reset_wait = run_start_pending = false;
        phase = 0.;
        step = 0;
        step_t.fill(0);
        for (uint32_t t = 0; t < kTracks; ++t) {
            auto &p = players[t];
            p.playing = t < pattern.track_count && p.armed;
            p.enter = p.stop = p.fired = p.skipped_cond = false;
            p.loop = 1;
            p.rng = seed_for(t);
        }
        trigger_all(b, i, data);
    }
    void process(ws::Block &b) {
        uint32_t serial = 0;
        const auto *data = b.data<LivePattern>(0, serial);
        if (serial != live_serial) {
            live_serial = serial;
            const bool previously_live = live_valid;
            live_valid = data && live_pattern_bounds(*data);
            // Recompute only bounded derived flags, never retain the block or
            // restart the player. Current gate, RNG, loop and phase survive.
            if (live_valid || previously_live) {
                for (uint32_t t = 0; t < kTracks; ++t) {
                    mod1_active[t] = mod2_active[t] = false;
                    const auto *view = live_valid ? data : nullptr;
                    for (uint32_t i = 0; i < track_length(t, view) && t < pattern.track_count; ++i) {
                        mod1_active[t] |= row_at(t, i, view).mod1 != 0.f;
                        mod2_active[t] |= row_at(t, i, view).mod2 != 0.f;
                    }
                }
            }
            const uint32_t tempo = live_valid ? data->tempo_source : pattern.tempo_source;
            if (tempo != live_tempo) {
                host_seen = host_was_playing = false;
                if (tempo == TempoInternal && !clock_connected) samples_per_step = internal_samples_per_step;
                live_tempo = tempo;
            }
        }
        if (!live_valid) data = nullptr;
        const bool external_clock = b.in(0).connected();
        const bool external_run = b.in(1).connected();
        const bool external_reset = b.in(2).connected();
        if (external_clock != clock_connected) {
            clock_schmitt.reset();
            clock_high = clock_seen = false;
            clock_samples = 0;
            samples_per_step = internal_samples_per_step;
            phase = 0.;
        }
        if (external_run != run_connected) {
            run_schmitt.reset();
            run_high = false;
            run_start_pending = false;
        }
        if (external_reset != reset_connected) {
            reset_schmitt.reset();
            reset_high = false;
        }
        clock_connected = external_clock;
        run_connected = external_run;
        reset_connected = external_reset;
        for (uint32_t t = 0; t < kTracks; ++t) {
            const uint32_t base = t * 5;
            for (uint32_t p = 0; p < 4; ++p) {
                b.out(base + p).set_channels(1);
                const bool constant =
                    t >= pattern.track_count || (p == 2 && !mod1_active[t] && (!data || players[t].mod1 == 0.f)) ||
                    (p == 3 && !mod2_active[t] && (!data || players[t].mod2 == 0.f));
                b.out(base + p).mark_constant(constant);
            }
            b.out(base + 4).set_channels(0);
            for (uint32_t port : {10 + t, 12 + t, 14 + t, 16 + t}) {
                b.out(port).set_channels(1);
                b.out(port).mark_constant(false);
            }
        }
        // Host tempo source (M3 TR2): an external clock cable still wins. The source is chosen
        // once per block and the frame loop is instantiated per source, so the default internal
        // source compiles to the same per-sample path as before.
        if ((data ? data->tempo_source : pattern.tempo_source) == TempoHost && !external_clock) {
            const ws2_transport *host = b.transport();
            const bool host_playing = host && (host->flags & WS2_PLAYING) && host->bpm > 0.;
            double host_step = 0.;
            if (host_playing) {
                samples_per_step = b.sample_rate() * 15. / host->bpm;
                host_step = host->bpm * 4. / (60. * b.sample_rate());
            }
            frames<true>(b, data, external_clock, external_run, external_reset, host, host_playing, host_step);
        } else {
            frames<false>(b, data, external_clock, external_run, external_reset, nullptr, false, 0.);
        }
    }
    // NOLINTNEXTLINE(bugprone-easily-swappable-parameters): mirrors the per-block locals of process().
    template <bool HostMode>
    void frames(ws::Block &b, const LivePattern *data, bool external_clock, bool external_run, bool external_reset,
                [[maybe_unused]] const ws2_transport *host, [[maybe_unused]] bool host_playing,
                [[maybe_unused]] double host_step) {
        const bool clocked = HostMode || external_clock;
        // A119: loop-invariant accessor handles, taken once per block after the
        // output layout is set. Values and the order of every operation are unchanged.
        const ws::Channel clock_in = external_clock ? b.in(0).ch(0) : ws::Channel{};
        const ws::Channel run_in = external_run ? b.in(1).ch(0) : ws::Channel{};
        const ws::Channel reset_in = external_reset ? b.in(2).ch(0) : ws::Channel{};
        std::array<ws::Channel, kParams> controls{};
        for (uint32_t p = 0; p < kParams; ++p) controls[p] = b.param(p).ch(0);
        std::array<std::array<float *, 8>, kTracks> outs{};
        for (uint32_t t = 0; t < kTracks; ++t) {
            const uint32_t base = t * 5;
            outs[t] = {b.out(base).ch(0), b.out(base + 1).ch(0), b.out(base + 2).ch(0), b.out(base + 3).ch(0),
                       b.out(10 + t).ch(0), b.out(12 + t).ch(0), b.out(14 + t).ch(0), b.out(16 + t).ch(0)};
        }
        for (uint32_t i = 0; i < b.frames(); ++i) {
            for (uint32_t t = 0; t < kTracks; ++t) {
                auto &p = players[t];
                // Only shortened final gates expire between step boundaries.
                // A full gate, including every legacy v1 pattern, continues to
                // use the original step boundary for byte-identical release.
                if (p.sounding.on && p.short_gate && p.gate_age >= p.gate_cutoff)
                    release(b, t, i);
                flush(b, t, i);
            }
            bool clock_rise = false, run_rise = false, run_fall = false, reset_rise = false;
            bool tick = false;
            if constexpr (HostMode) {
                if (host_playing) {
                    // Sixteenth position derives from the beat; it is not integrated here.
                    const double position = (host->beat * 4.) + (static_cast<double>(i) * host_step);
                    const double floor_position = std::floor(position);
                    const auto index = static_cast<int64_t>(floor_position);
                    tick = host_seen ? index != host_sixteenth : position == floor_position;
                    host_sixteenth = index;
                    host_seen = true;
                } else if (host_was_playing || host_seen) {
                    // Host stopped: steps hold, owed gates close, own run state is kept.
                    release_all(b, i);
                    host_seen = false;
                }
                host_was_playing = host_playing;
            }
            if (external_clock) {
                const bool now = clock_schmitt.process(clock_in[i]);
                clock_rise = now && !clock_high;
                clock_high = now;
                if (clock_samples != UINT64_MAX) ++clock_samples;
                if (clock_rise) {
                    if (clock_seen) samples_per_step = static_cast<double>(clock_samples);
                    clock_seen = true;
                    clock_samples = 0;
                }
                tick = clock_rise;
            }
            if (external_run) {
                const bool now = run_schmitt.process(run_in[i]);
                run_rise = now && !run_high;
                run_fall = !now && run_high;
                run_high = now;
            }
            if (external_reset) {
                const bool now = reset_schmitt.process(reset_in[i]);
                reset_rise = now && !reset_high;
                reset_high = now;
            }
            std::array<bool, kParams> rise{};
            for (uint32_t p = 0; p < kParams; ++p) rise[p] = edge(controls[p], p, i);
            bool started = false;
            // A146: a second global STOP rise within the window of the queuing rise stops now.
            const bool double_stop = rise[1] && running && stop_queued &&
                                     static_cast<double>(stop_age + static_cast<int64_t>(i)) <=
                                         b.sample_rate() * kDoubleStopSeconds;
            if (rise[2] || reset_rise) { // RESET > STOP > MUTE > START > step advance.
                release_all(b, i);
                phase = 0.;
                step = 0;
                step_t.fill(0);
                reset_wait = running;
                stop_queued = false;
                for (auto &p : players) {
                    p.enter = p.stop = p.fired = p.skipped_cond = false;
                    p.loop = 1;
                    p.rng = seed_for(static_cast<uint32_t>(&p - players.data()));
                    p.playing = running && p.armed;
                }
                run_start_pending = false;
            } else if (run_fall || double_stop) {
                // External STOP or a double press: release in this frame; RESET takes precedence.
                release_all(b, i);
                running = stop_queued = reset_wait = run_start_pending = false;
                for (auto &p : players) p.playing = p.enter = p.stop = p.fired = p.skipped_cond = false;
            } else {
                if (rise[1] && running && !stop_queued) {
                    stop_queued = true; // Stops at loop end; a late second press leaves it queued.
                    stop_age = -static_cast<int64_t>(i);
                }
                for (uint32_t t = 0; t < kTracks; ++t) {
                    auto &p = players[t];
                    if (!rise[5 + t * 3] || t >= pattern.track_count) continue;
                    if (p.enter) p.enter = false; // STOP cancels a queued entry.
                    else if (running && p.playing) p.stop = !p.stop;
                    else if (!running) p.armed = false;
                }
                if (rise[3]) {
                    muted = !muted;
                    if (muted) release_all(b, i);
                }
                for (uint32_t t = 0; t < kTracks; ++t) {
                    if (t >= pattern.track_count || !rise[6 + t * 3]) continue;
                    players[t].muted = !players[t].muted;
                    if (effective_mute(t)) release(b, t, i);
                }
                // Within START precedence, apply track arming before global START.
                // A simultaneous STOP always wins over START at its scope.
                for (uint32_t t = 0; t < kTracks; ++t) {
                    if (t >= pattern.track_count || !rise[4 + t * 3] || rise[5 + t * 3]) continue;
                    auto &p = players[t];
                    p.armed = true;
                    if (!running) continue;
                    if (p.playing) p.stop = false;
                    else p.enter = true;
                }
                if (run_rise && !running) {
                    run_start_pending = true; // An external run edge begins on the next tick.
                    phase = 0.;
                }
                if (rise[0] && !rise[1]) {
                    if (running) stop_queued = false;
                    else if constexpr (HostMode) run_start_pending = true; // Step 1 lands on the host grid.
                    else {
                        start_transport(b, i, data);
                        started = true;
                    }
                }
                if (run_start_pending && !running && !clocked) phase += 1.;
                if (run_start_pending && !running && !run_rise &&
                    (clocked ? tick : phase >= samples_per_step)) {
                    start_transport(b, i, data);
                    started = true;
                }
                if (running && !started) {
                    if (clocked || ++phase >= samples_per_step) {
                        if (clocked && !tick) {
                            // A missing master pulse holds position but gate ages still advance.
                        } else {
                            if (!clocked) phase -= samples_per_step;
                            if (reset_wait) {
                                step = 0;
                                step_t.fill(0);
                                reset_wait = false;
                            } else {
                                boundary(b, i, data);
                            }
                            if (running) trigger_all(b, i, data);
                        }
                    }
                }
            }
            for (uint32_t t = 0; t < kTracks; ++t) {
                const auto &p = players[t];
                const auto &o = outs[t];
                o[0][i] = p.pitch;
                o[1][i] = p.sounding.on ? 1.f : 0.f;
                o[2][i] = p.mod1;
                o[3][i] = p.mod2;
                // STOP is complete only after the global transport, this track and
                // every owed release have stopped. A disarmed track under a running
                // transport is not stopped; a refused NOTE_OFF keeps the position.
                const bool active = running || p.playing || p.pending.on || p.sounding.on;
                o[4][i] = active ? static_cast<float>(step_t[t]) : -1.f;
                o[5][i] = static_cast<float>(p.loop & 0xffffu);
                o[6][i] = p.fired ? 1.f : 0.f;
                o[7][i] = static_cast<float>(p.loop >> 16u);
                if (p.sounding.on) players[t].gate_age += 1.;
            }
        }
        if (stop_queued && stop_age < (int64_t{1} << 40)) stop_age += static_cast<int64_t>(b.frames());
    }
};
} // namespace groove
#ifdef GROOVE_RESTORE_EMIT
#pragma pop_macro("emit")
#undef GROOVE_RESTORE_EMIT
#endif
