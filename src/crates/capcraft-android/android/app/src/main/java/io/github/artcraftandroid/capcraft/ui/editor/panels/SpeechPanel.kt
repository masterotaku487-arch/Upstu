package io.github.artcraftandroid.capcraft.ui.editor.panels

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import io.github.artcraftandroid.capcraft.core.SpeechListener
import io.github.artcraftandroid.capcraft.core.SpeechModel
import io.github.artcraftandroid.capcraft.core.TimelineView
import io.github.artcraftandroid.capcraft.core.Voice
import io.github.artcraftandroid.capcraft.core.hasMyVoice
import io.github.artcraftandroid.capcraft.core.myVoiceId
import io.github.artcraftandroid.capcraft.ui.editor.Panel
import io.github.artcraftandroid.capcraft.core.cancelSpeech
import io.github.artcraftandroid.capcraft.core.captionModels
import io.github.artcraftandroid.capcraft.core.downloadSpeechModel
import io.github.artcraftandroid.capcraft.core.voiceModels
import io.github.artcraftandroid.capcraft.core.voices
import io.github.artcraftandroid.capcraft.engine.Threads
import io.github.artcraftandroid.capcraft.engine.userMessage
import io.github.artcraftandroid.capcraft.ui.Palette
import io.github.artcraftandroid.capcraft.ui.Type
import io.github.artcraftandroid.capcraft.ui.editor.EditorViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What the panel is doing. */
private sealed interface Job {
    data object Idle : Job
    data class Running(val label: String, val fraction: Float) : Job
}

/**
 * Auto captions ([captions]) or reading the title [clipId] aloud. The model is downloaded once, on
 * first use, with its size shown; everything then runs on the phone.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SpeechPanel(vm: EditorViewModel, captions: Boolean, clipId: String?) {
    val scope = rememberCoroutineScope()
    var models by remember { mutableStateOf<List<SpeechModel>>(emptyList()) }
    var voiceList by remember { mutableStateOf<List<Voice>>(emptyList()) }
    var model by remember { mutableIntStateOf(0) }
    var voice by remember { mutableStateOf<Int?>(null) }
    var manner by remember { mutableIntStateOf(0) }
    var job by remember { mutableStateOf<Job>(Job.Idle) }
    var refresh by remember { mutableIntStateOf(0) }
    // captions made before, which new ones replace unless this is unticked
    val existing = remember(vm.timeline?.revision) { runCatching { vm.session?.captionCount()?.toInt() }.getOrNull() ?: 0 }
    var replace by remember { mutableStateOf(true) }
    // with no title to read, the words are typed here (text to audio)
    var words by remember { mutableStateOf("") }

    LaunchedEffect(refresh) {
        withContext(Threads.thumbnails) {
            runCatching {
                if (captions) {
                    // the smallest multilingual model and the English one
                    captionModels().filter { it.id == "tiny" || it.id == "base.en" || it.id == "base" }
                } else {
                    // the one that reads words by their meaning first, then the compact Kokoro
                    voiceModels().sortedBy { m ->
                        when {
                            m.family == "supertonic" -> 0
                            m.id.contains("kokoro-int8") -> 1
                            m.id.contains("kokoro") -> 2
                            else -> 3
                        }
                    }
                }
            }.getOrDefault(emptyList()) to runCatching {
                // voices read as they are, not cloned from a recording
                if (captions) emptyList() else voices().filter { !it.name.contains("clone", ignoreCase = true) }
            }.getOrDefault(emptyList())
        }.let { (m, v) ->
            models = m
            voiceList = v
            if (voice == null) voice = v.firstOrNull { it.family == m.getOrNull(model)?.family }?.id
        }
    }
    DisposableEffect(Unit) { onDispose { if (job is Job.Running) runCatching { cancelSpeech() } } }

    val listener = remember {
        object : SpeechListener {
            override fun onProgress(fraction: Float, stage: String) {
                scope.launch(Dispatchers.Main) {
                    val label = when (stage) {
                        "download" -> "Baixando"
                        "unpack" -> "Descompactando"
                        "read" -> "Lendo o áudio"
                        "load" -> "Carregando"
                        else -> if (captions) "Reconhecendo" else "Gerando"
                    }
                    job = Job.Running(label, fraction)
                }
            }

            override fun onDone(result: TimelineView?) {
                scope.launch(Dispatchers.Main) {
                    job = Job.Idle
                    if (result != null) {
                        vm.applyView(result)
                        vm.panel = null
                        vm.message = if (captions) "Legendas adicionadas" else "Fala adicionada"
                    } else {
                        refresh++
                    }
                }
            }

            override fun onFailed(message: String) {
                scope.launch(Dispatchers.Main) {
                    job = Job.Idle
                    vm.message = message
                }
            }
        }
    }

    val chosen = models.getOrNull(model)
    val typed = !captions && clipId == null
    PanelFrame(if (captions) "Legendas automáticas" else if (typed) "Texto para áudio" else "Texto para fala", vm, tall = true) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 8.dp)) {
            if (typed) {
                androidx.compose.foundation.text.BasicTextField(
                    value = words,
                    onValueChange = { words = it.take(600) },
                    textStyle = Type.Body.copy(color = Palette.Text),
                    cursorBrush = androidx.compose.ui.graphics.SolidColor(Palette.Accent),
                    decorationBox = { inner ->
                        Box {
                            if (words.isEmpty()) Text("Type the words to be read aloud", style = Type.Body.copy(color = Palette.TextSecondary))
                            inner()
                        }
                    },
                    modifier = Modifier.fillMaxWidth().height(96.dp).clip(RoundedCornerShape(8.dp)).background(Color(0xFF3A3A3A)).padding(12.dp),
                )
                Spacer(Modifier.height(12.dp))
            }
            Text(if (captions) "Idioma falado" else "Modelo de voz", style = Type.Small)
            Spacer(Modifier.height(8.dp))
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                models.forEachIndexed { i, m ->
                    val label = when (m.id) {
                        "tiny" -> "Auto (fast)"
                        "base" -> "Auto"
                        "base.en" -> "English"
                        else -> m.label
                    }
                    Chip("$label · ${mb(m.sizeBytes)}${if (m.downloaded) "" else " ↓"}", i == model) {
                        model = i
                        // a voice of another model cannot read for this one
                        if (!captions && voiceList.none { it.id == voice && it.family == m.family }) voice = voiceList.firstOrNull { it.family == m.family }?.id
                    }
                }
            }
            if (!captions) {
                Spacer(Modifier.height(12.dp))
                Text("Voice", style = Type.Small)
                Spacer(Modifier.height(8.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    // the user's own, recorded by them; only Pocket reads in one
                    if (chosen?.family == "pocket") {
                        Chip("Minha voz", voice == myVoiceId()) {
                            if (hasMyVoice()) voice = myVoiceId() else vm.panel = Panel.MyVoice
                        }
                        if (voice == myVoiceId()) Chip("Alterar minha voz", false) { vm.panel = Panel.MyVoice }
                    }
                    voiceList.filter { chosen == null || it.family == chosen.family }.take(40).forEach { v ->
                        Chip(voiceLabel(v.name), voice == v.id) { voice = v.id }
                    }
                }
            }
            if (!captions && clipId == null) {
                Spacer(Modifier.height(12.dp))
                Text("Estilo de voz", style = Type.Small)
                Spacer(Modifier.height(8.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    MANNERS.forEachIndexed { i, m ->
                        Chip(m.name, i == manner) {
                            manner = i
                            // a manner reads best in the voice it was made for, when that one is there
                            m.voice?.let { wanted -> voiceList.firstOrNull { it.name == wanted && it.family == chosen?.family }?.let { voice = it.id } }
                        }
                    }
                }
            }
            if (captions && existing > 0) {
                Spacer(Modifier.height(8.dp))
                CheckChip("Clear current captions", replace) { replace = !replace }
            }
            Spacer(Modifier.height(16.dp))
            when (val j = job) {
                is Job.Running -> {
                    Text(j.label, style = Type.Small)
                    Spacer(Modifier.height(6.dp))
                    LinearProgressIndicator(
                        progress = { j.fraction },
                        modifier = Modifier.fillMaxWidth(),
                        color = Palette.Accent,
                        trackColor = Palette.Disabled,
                    )
                    Spacer(Modifier.height(10.dp))
                    Text("Cancelar", style = Type.BodyStrong, modifier = Modifier.clickable { runCatching { cancelSpeech() }; job = Job.Idle })
                }
                Job.Idle -> {
                    val m = chosen
                    val ready = m?.downloaded == true
                    val label = when {
                        m == null -> "…"
                        !ready -> "Download (${mb(m.sizeBytes)})"
                        captions -> "Generate"
                        else -> "Generate"
                    }
                    Box(
                        Modifier.fillMaxWidth().height(44.dp).clip(RoundedCornerShape(8.dp))
                            .background(if (m == null || (!captions && ready && voice == null)) Palette.Card else Palette.Accent)
                            .clickable(enabled = m != null) {
                                val target = m ?: return@clickable
                                if (!target.downloaded) {
                                    job = Job.Running("Baixando", 0f)
                                    runCatching { downloadSpeechModel(target.id, target.family, listener) }
                                        .onFailure { job = Job.Idle; vm.message = it.userMessage }
                                    return@clickable
                                }
                                val s = vm.session ?: return@clickable
                                if (captions) {
                                    job = Job.Running("Lendo o áudio", 0f)
                                    scope.launch(Threads.commands) {
                                        runCatching { s.autoCaptions(target.id, replace && existing > 0, listener) }
                                            .onFailure { e -> launch(Dispatchers.Main) { job = Job.Idle; vm.message = e.userMessage } }
                                    }
                                } else {
                                    val v = voice ?: return@clickable
                                    if (typed && words.isBlank()) return@clickable
                                    job = Job.Running("Gerando", 0f)
                                    val at = vm.playhead
                                    scope.launch(Threads.commands) {
                                        runCatching {
                                            val m = MANNERS[manner]
                                            when {
                                                clipId != null -> s.textToSpeech(clipId, target.id, v, listener)
                                                manner == 0 -> s.speakText(words, at, target.id, v, listener)
                                                else -> s.speakStyled(words, at, target.id, v, m.speed, m.pauses, m.effects, listener)
                                            }
                                        }.onFailure { e -> launch(Dispatchers.Main) { job = Job.Idle; vm.message = e.userMessage } }
                                    }
                                }
                            },
                        contentAlignment = Alignment.Center,
                    ) { Text(label, style = Type.BodyStrong.copy(color = if (m == null) Palette.TextSecondary else Palette.OnAccent)) }
                    Spacer(Modifier.height(8.dp))
                    Text(
                        when {
                            chosen?.family != "supertonic" -> "Runs on this phone. The model is downloaded once."
                            else -> "Runs on this phone. The model is downloaded once, under its OpenRAIL-M licence: not for deceiving or harming anyone, or speaking as a real person without their consent. 31 languages."
                        },
                        style = Type.Tiny,
                    )
                }
            }
        }
    }
}

/** A way of reading: its pace and breaths, the voice it suits, and what is done to the sound after. */
private class Manner(val name: String, val speed: Float, val pauses: Float, val voice: String?, val effects: String)

private val MANNERS = listOf(
    Manner("Natural", 1f, 0.2f, null, "[]"),
    // slow and low, with a hall's long tail: a film trailer's voice
    Manner(
        "Epic narrator", 0.86f, 0.55f, "supertonic_m5",
        """[{"id":"concat.deep","params":{"pitch":-2,"body":5}},{"id":"concat.bass","params":{"gain":4}},{"id":"concat.hall","params":{"size":45}}]""",
    ),
    Manner("Contador de histórias", 0.92f, 0.45f, "supertonic_m2", """[{"id":"concat.deep","params":{"pitch":-1,"body":3}},{"id":"concat.room","params":{"size":30}}]"""),
    Manner("Locutor", 1.06f, 0.25f, "supertonic_m1", """[{"id":"concat.bass","params":{"gain":3}}]"""),
    Manner("Calmo", 0.9f, 0.5f, "supertonic_f2", "[]"),
)

@Composable
private fun Chip(label: String, selected: Boolean, onClick: () -> Unit) {
    Box(
        Modifier.clip(RoundedCornerShape(16.dp)).background(if (selected) Palette.Text else Palette.Card).clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 7.dp),
    ) { Text(label, style = Type.Small.copy(color = if (selected) Palette.Black else Palette.Text)) }
}

/** A voice's name as people read it: "af_heart" is Heart (US), "bm_george" George (UK). */
private fun voiceLabel(raw: String): String {
    val parts = raw.split('_')
    if (parts.first() == "supertonic") return (if (parts.last().startsWith("f")) "Woman " else "Man ") + parts.last().drop(1)
    val name = parts.last().replaceFirstChar { it.uppercase() }
    val accent = when (parts.firstOrNull()?.firstOrNull()) {
        'a' -> " (US)"
        'b' -> " (UK)"
        'j' -> " (JP)"
        'z' -> " (ZH)"
        'e' -> " (ES)"
        'f' -> " (FR)"
        'h' -> " (HI)"
        'i' -> " (IT)"
        'p' -> " (PT)"
        else -> ""
    }
    return if (parts.size >= 2 && parts.first().length == 2) "$name$accent" else name
}

private fun mb(bytes: ULong): String = "%.0f MB".format(bytes.toLong() / 1_048_576.0)

@Suppress("unused")
private val unusedFloat = mutableFloatStateOf(0f)
