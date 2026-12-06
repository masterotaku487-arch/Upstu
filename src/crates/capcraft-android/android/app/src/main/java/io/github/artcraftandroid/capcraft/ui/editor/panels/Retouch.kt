package io.github.artcraftandroid.capcraft.ui.editor.panels

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import io.github.artcraftandroid.capcraft.ui.Glyph
import io.github.artcraftandroid.capcraft.ui.LucideIcons
import io.github.artcraftandroid.capcraft.ui.Palette
import io.github.artcraftandroid.capcraft.ui.Type
import io.github.artcraftandroid.capcraft.ui.editor.EditorViewModel
import kotlin.math.roundToInt
import io.github.artcraftandroid.capcraft.core.SpeechListener
import io.github.artcraftandroid.capcraft.core.TimelineView
import io.github.artcraftandroid.capcraft.engine.Threads
import io.github.artcraftandroid.capcraft.engine.userMessage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

private const val RETOUCH = "capcraft.retouch"

/** The retouch link on [clipId] with [key] set to [value], or taken off ([key] null). */
private fun setRetouch(vm: EditorViewModel, clipId: String, key: String?, value: Double, gesture: String?) {
    val chain = vm.clipJson(clipId)?.optJSONArray("videoEffects") ?: JSONArray()
    val next = JSONArray()
    var placed = false
    for (i in 0 until chain.length()) {
        val link = chain.getJSONObject(i)
        if (link.optString("id") != RETOUCH) {
            next.put(link)
        } else if (key != null) {
            val params = link.optJSONObject("params") ?: JSONObject()
            next.put(link.put("params", params.put(key, value)))
            placed = true
        }
    }
    if (key != null && !placed) {
        // a new retouch starts with no smoothing, so only the slider moved shows
        next.put(JSONObject().put("id", RETOUCH).put("params", JSONObject().put("soften", 0).put("brighten", 0).put(key, value)))
    }
    vm.patch(clipId, JSONObject().put("videoEffects", next), gesture)
}

/**
 * Retouch: skin smoothed and brightened. Once Retouch is on a picture, the skin model finds the
 * face's and the body's skin on the phone (built in, nothing to download), with its progress here;
 * until it has, skin is told from the rest by its colour, so a warm wall may soften a little with it.
 */
@Composable
fun RetouchPanel(vm: EditorViewModel) {
    val clip = vm.selectedClip ?: run { vm.panel = null; return }
    val params = remember(clip.json) {
        vm.clipJson(clip.id)?.optJSONArray("videoEffects")?.let { chain ->
            (0 until chain.length()).map { chain.getJSONObject(it) }.firstOrNull { it.optString("id") == RETOUCH }
        }?.optJSONObject("params")
    }
    val scope = rememberCoroutineScope()
    // how far finding the clip's skin has got, while it runs
    var finding by remember(clip.id) { mutableStateOf<Float?>(null) }
    val listener = remember(clip.id) {
        object : SpeechListener {
            override fun onProgress(fraction: Float, stage: String) {
                scope.launch(Dispatchers.Main) { finding = fraction }
            }

            override fun onDone(result: TimelineView?) {
                scope.launch(Dispatchers.Main) {
                    finding = null
                    result?.let { vm.applyView(it) }
                }
            }

            override fun onFailed(message: String) {
                scope.launch(Dispatchers.Main) {
                    finding = null
                    vm.message = message
                }
            }
        }
    }
    // the skin found once Retouch is on a picture, and again for a stretch of it not looked at yet
    val retouched = params != null
    LaunchedEffect(clip.id, retouched) {
        val s = vm.session ?: return@LaunchedEffect
        if (!retouched || (clip.kind != "video" && clip.kind != "image")) return@LaunchedEffect
        withContext(Threads.commands) {
            runCatching {
                if (s.skinMissing(clip.id)) {
                    withContext(Dispatchers.Main) { finding = 0f }
                    s.findSkin(clip.id, listener)
                }
            }.onFailure { e -> withContext(Dispatchers.Main) { finding = null; vm.message = e.userMessage } }
        }
    }
    PanelFrame("Retoque", vm, height = 240.dp, titleOnTop = true, left = {
        Row(
            Modifier.clickable(enabled = params != null) { setRetouch(vm, clip.id, null, 0.0, null) }.padding(vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val tint = if (params != null) Palette.DockText else Palette.Disabled
            Glyph(LucideIcons.RotateCcw, tint, size = 16.dp)
            Spacer(Modifier.width(6.dp))
            Text("Redefinir", style = Type.Small.copy(color = tint))
        }
    }) {
        Column(Modifier.fillMaxWidth().padding(top = 18.dp)) {
            finding?.let { done ->
                Text(
                    "Finding skin  ${(done * 100).roundToInt()}%",
                    style = Type.Small.copy(color = Palette.TextSecondary),
                    modifier = Modifier.padding(start = 20.dp, bottom = 8.dp),
                )
            }
            RetouchSlider(vm, clip.id, "Smooth", "soften", params?.optDouble("soften", 0.0) ?: 0.0)
            Spacer(Modifier.height(10.dp))
            RetouchSlider(vm, clip.id, "Brighten", "brighten", params?.optDouble("brighten", 0.0) ?: 0.0)
        }
    }
}

@Composable
private fun RetouchSlider(vm: EditorViewModel, clipId: String, label: String, key: String, value: Double) {
    var held by remember(clipId, key) { mutableStateOf<Float?>(null) }
    ValueSlider(
        value = held ?: value.toFloat(),
        range = 0f..100f,
        label = { "${it.roundToInt()}" },
        onChange = {
            held = it
            setRetouch(vm, clipId, key, it.toDouble(), "retouch-$key")
        },
        onDone = {
            held = null
            vm.endGesture()
        },
        title = label,
    )
}
