package io.github.artcraftandroid.capcraft.ui.editor.panels

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.artcraftandroid.capcraft.ui.Palette
import io.github.artcraftandroid.capcraft.ui.Type
import io.github.artcraftandroid.capcraft.core.trailerPlan
import io.github.artcraftandroid.capcraft.engine.Threads
import io.github.artcraftandroid.capcraft.ui.editor.EditorViewModel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

private val LENGTHS = listOf(30 to "30s", 60 to "1 min", 90 to "90s", 120 to "2 min")
private val STYLES = listOf("shonen" to "Ação", "suspense" to "Suspense", "epic" to "Épico")

/** Auto highlight: how long a short to make of the main track's liveliest moments. */
@Composable
fun AutoHighlightPanel(vm: EditorViewModel, trailerMode: Boolean = false) {
    var length by remember { mutableIntStateOf(30) }
    var style by remember { mutableStateOf("epic") }
    var cards by remember { mutableIntStateOf(3) }
    var stinger by remember { mutableStateOf(true) }
    var working by remember { mutableStateOf(false) }
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    PanelFrame(if (trailerMode) "Criador de trailers" else "Destaques automáticos", vm, height = if (trailerMode) 430.dp else 260.dp) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState())) {
            Text(
                if (trailerMode) "Monte um trailer em três atos usando o planejador cinematográfico Rust e os melhores momentos do vídeo."
                else "Mantém os momentos mais intensos, encontrados pelo áudio, e corta o restante. Desfazer restaura tudo.",
                style = Type.Small,
                modifier = Modifier.padding(horizontal = 18.dp, vertical = 14.dp),
            )
            ChoiceRow("Duração", LENGTHS, length) { length = it }
            if (trailerMode) {
                ChoiceRow("Estilo", STYLES.map { it.first to it.second }, style) { style = it }
                ChoiceRow("Cartelas", listOf(0 to "0", 1 to "1", 2 to "2", 3 to "3"), cards) { cards = it }
                ToggleRow("Cena final após o título", stinger) { stinger = it }
            }
            Spacer(Modifier.height(12.dp))
            Box(Modifier.padding(horizontal = 16.dp)) {
                WideButton(if (working) "Analisando" else if (trailerMode) "Montar trailer" else "Criar destaques", !working) {
                    working = true
                    scope.launch {
                        runCatching {
                            if (trailerMode) {
                                val json = withContext(Threads.commands) { trailerPlan(length.toUInt(), style, cards.toUInt(), stinger) }
                                val total = JSONObject(json).optDouble("total", length.toDouble())
                                vm.message = "Roteiro ${styleLabel(style)} pronto: ${"%.1f".format(total)} s"
                            }
                            val before = vm.timeline?.revision
                            vm.edit(settled = { working = false }) {
                                autoHighlight(length * 1_000_000L).also { if (it.revision != before) vm.panel = null }
                            }
                        }.onFailure {
                            working = false
                            vm.message = it.message ?: "Não foi possível montar o trailer"
                        }
                    }
                }
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}

@Composable
private fun <T> ChoiceRow(title: String, values: List<Pair<T, String>>, selected: T, onSelected: (T) -> Unit) {
    Text(title, style = Type.Small, modifier = Modifier.padding(horizontal = 18.dp, vertical = 4.dp))
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        values.forEach { (value, label) ->
            val on = value == selected
            Box(
                Modifier.weight(1f).height(40.dp).clip(RoundedCornerShape(8.dp)).background(Color(0xFF333333))
                    .border(1.5.dp, if (on) Palette.Accent else Color.Transparent, RoundedCornerShape(8.dp))
                    .clickable { onSelected(value) },
                contentAlignment = Alignment.Center,
            ) { Text(label, style = Type.Body.copy(fontSize = 13.sp, color = if (on) Palette.Accent else Palette.Text)) }
        }
    }
}

@Composable
private fun ToggleRow(title: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().clickable { onChange(!checked) }.padding(horizontal = 18.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(
            Modifier.size(22.dp).clip(RoundedCornerShape(6.dp)).background(if (checked) Palette.Accent else Color(0xFF333333))
                .border(1.dp, if (checked) Palette.Accent else Palette.TextSecondary, RoundedCornerShape(6.dp)),
            contentAlignment = Alignment.Center,
        ) { if (checked) Text("✓", style = Type.Body.copy(color = Color.White, fontSize = 14.sp)) }
        Text(title, style = Type.Body, modifier = Modifier.padding(start = 10.dp))
    }
}

private fun styleLabel(style: String) = when (style) {
    "shonen" -> "ação"
    "suspense" -> "suspense"
    else -> "épico"
}
