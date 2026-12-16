"""The site's words: (Portuguese, as in src/index.html; English; Spanish).

build.py swaps each Portuguese string for the language being built, the
longest first, in the page's text and attributes (never in its styles or
drawings). A string with markup in it is swapped whole, so a sentence with a
bold word in the middle is translated as one sentence.
"""

T = [
    # ---- head
    ("Free Dive · o agente de IA que mergulha na sua tela",
     "Free Dive · the AI agent that dives into your screen",
     "Free Dive · el agente de IA que se sumerge en tu pantalla"),
    ("Free Dive é um agente de IA gratuito e de código aberto para Windows: aperte Ctrl+Espaço, fale ou escreva, e ele "
     "clica, digita e rola na tela por você, usando a sua assinatura do ChatGPT ou do Claude.",
     "Free Dive is a free, open-source AI agent for Windows: press Ctrl+Space, speak or type, and it clicks, types and "
     "scrolls on your screen for you, on your own ChatGPT or Claude plan.",
     "Free Dive es un agente de IA gratuito y de código abierto para Windows: pulsa Ctrl+Espacio, habla o escribe, y hace "
     "clic, escribe y desplaza la pantalla por ti, con tu suscripción de ChatGPT o Claude."),
    ("Aperte Ctrl+Espaço, fale ou escreva. Ele clica, digita e rola por você, no Windows, com a sua assinatura do ChatGPT "
     "ou do Claude.",
     "Press Ctrl+Space, speak or type. It clicks, types and scrolls for you on Windows, on your own ChatGPT or Claude plan.",
     "Pulsa Ctrl+Espacio, habla o escribe. Hace clic, escribe y desplaza por ti en Windows, con tu suscripción de ChatGPT "
     "o Claude."),
    # ---- nav and hero
    ("Recursos", "Features", "Funciones"),
    ("A gota", "The drop", "La gota"),
    ("Modos", "Modes", "Modos"),
    ("Privacidade", "Privacy", "Privacidad"),
    ("Instalar no Windows", "Install on Windows", "Instalar en Windows"),
    ("Instalar", "Install", "Instalar"),
    ("Ícone do Free Dive", "Free Dive icon", "Icono de Free Dive"),
    ("Para Windows 10 e 11", "For Windows 10 and 11", "Para Windows 10 y 11"),
    ("Fale. Ele mergulha.", "Say it. It dives in.", "Dilo. Se sumerge."),
    ("Aperte <b>Ctrl+Espaço</b>, fale ou escreva, e ele clica, digita e rola pela tela por você. <b>Gratuito, de código "
     "aberto</b>, e usa a <b>sua assinatura</b> do ChatGPT ou do Claude, sem chave de API.",
     "Press <b>Ctrl+Space</b>, speak or type, and it clicks, types and scrolls on your screen for you. <b>Free and open "
     "source</b>, and it runs on <b>your own plan</b> of ChatGPT or Claude, no API key.",
     "Pulsa <b>Ctrl+Espacio</b>, habla o escribe, y hace clic, escribe y desplaza la pantalla por ti. <b>Gratis y de "
     "código abierto</b>, y usa <b>tu suscripción</b> de ChatGPT o Claude, sin clave de API."),
    ("Ver no GitHub ›", "View on GitHub ›", "Ver en GitHub ›"),
    ("Área de trabalho com a barra do Free Dive no topo e a gota azul digitando um item numa lista de compras no Bloco "
     "de Notas",
     "A desktop with the Free Dive bar at the top and the blue drop typing an item into a shopping list in Notepad",
     "Un escritorio con la barra de Free Dive arriba y la gota azul escribiendo un artículo en una lista de compras en "
     "el Bloc de notas"),
    ("Lista de compras.txt – Bloco de Notas", "Shopping list.txt – Notepad", "Lista de compras.txt – Bloc de notas"),
    ("<span>Arquivo</span><span>Editar</span><span>Exibir</span>", "<span>File</span><span>Edit</span><span>View</span>",
     "<span>Archivo</span><span>Edición</span><span>Ver</span>"),
    ("Mercado de sábado<br>· pão integral<br>· café<br>· frutas para a semana<br><span class=\"typed\">· leite de aveia</span>",
     "Saturday groceries<br>· whole-wheat bread<br>· coffee<br>· fruit for the week<br><span class=\"typed\">· oat milk</span>",
     "Mercado del sábado<br>· pan integral<br>· café<br>· fruta para la semana<br><span class=\"typed\">· leche de avena</span>"),
    ("Digitando “leite de aveia”", "Typing “oat milk”", "Escribiendo “leche de avena”"),
    ("Põe leite de aveia na lista de compras", "Add oat milk to the shopping list", "Añade leche de avena a la lista de compras"),
    ("No app ▾", "In app ▾", "En la app ▾"),
    ("Cena ilustrativa: a barra do Ctrl+Espaço no topo e a gota trabalhando no Bloco de Notas, no modo No app.",
     "Illustration: the Ctrl+Space bar at the top and the drop at work in Notepad, in In app mode.",
     "Ilustración: la barra de Ctrl+Espacio arriba y la gota trabajando en el Bloc de notas, en el modo En la app."),
    ("Com a sua assinatura, sem chave, ou com a chave que preferir",
     "On your own plan, no key, or with the key you prefer",
     "Con tu suscripción, sin clave, o con la clave que prefieras"),
    # ---- features
    ("Você pede.<br>Ele resolve na tela.", "You ask.<br>It gets it done on screen.", "Tú pides.<br>Él lo resuelve en pantalla."),
    ("Sem roteiro, sem macro. Diga em português o que quer, e o Free Dive vê a tela, planeja e age.",
     "No scripts, no macros. Say what you want in your own words, and Free Dive sees the screen, plans and acts.",
     "Sin guiones ni macros. Di lo que quieres con tus palabras, y Free Dive ve la pantalla, planifica y actúa."),
    ("Fale ou escreva", "Speak or type", "Habla o escribe"),
    ("Ctrl+Espaço abre a barra,<br>de qualquer lugar.", "Ctrl+Space opens the bar,<br>from anywhere.",
     "Ctrl+Espacio abre la barra,<br>desde cualquier lugar."),
    ("Uma barra no topo da tela. Ele ouve a sua voz no próprio PC, entende português e lembra da conversa: “abre esse "
     "email” funciona depois de “qual o último email?”.",
     "A bar at the top of the screen. It hears your voice on your own PC, understands your language and remembers the "
     "conversation: “open that email” works after “what's my latest email?”.",
     "Una barra arriba de la pantalla. Escucha tu voz en tu propio PC, entiende tu idioma y recuerda la conversación: "
     "“abre ese correo” funciona después de “¿cuál es mi último correo?”."),
    ("Abre o Bloco de Notas e faz minha lista", "Open Notepad and write my list", "Abre el Bloc de notas y haz mi lista"),
    ("Ctrl Espaço", "Ctrl Space", "Ctrl Espacio"),
    ("Para na hora", "Stops at once", "Se detiene al instante"),
    ("Esc duas vezes para tudo.", "Esc twice stops everything.", "Esc dos veces lo detiene todo."),
    ("Em qualquer modo, em até um segundo.", "In any mode, within one second.", "En cualquier modo, en menos de un segundo."),
    ("Revisa antes", "Reviews first", "Revisa antes"),
    ("antes de enviar ou apagar.", "before sending or deleting.", "antes de enviar o borrar."),
    ("Mexa no mouse e cancela. Pagamento, cartão e senha pedem um Sim seu.",
     "Move the mouse to cancel. Payments, cards and passwords wait for your Yes.",
     "Mueve el ratón y se cancela. Pagos, tarjetas y contraseñas esperan tu Sí."),
    ("Só neste app", "Just this app", "Solo en esta app"),
    ("Ele vê só o que você deixar.", "It sees only what you allow.", "Solo ve lo que tú permites."),
    ("Escolha um app e só as janelas dele são capturadas e lidas. O resto da tela vai preto, e campos de senha nunca são "
     "lidos.",
     "Pick an app and only its windows are captured and read. The rest of the screen goes black, and password fields are "
     "never read.",
     "Elige una app y solo sus ventanas se capturan y se leen. El resto de la pantalla queda en negro, y los campos de "
     "contraseña nunca se leen."),
    ('<div class="app">Bloco de Notas</div>', '<div class="app">Notepad</div>', '<div class="app">Bloc de notas</div>'),
    ("Passo a passo", "Step by step", "Paso a paso"),
    ("Cada ação, registrada.", "Every action, on record.", "Cada acción, registrada."),
    ("Clica, digita e rola pelo UI Automation do Windows, e mostra cada passo.",
     "It clicks, types and scrolls through Windows UI Automation, and shows every step.",
     "Hace clic, escribe y desplaza con UI Automation de Windows, y muestra cada paso."),
    ("<div>Clicou em “Arquivo”<em>feito</em></div><div>Digitou a lista<em>feito</em></div><div>Tela sem mudança<em "
     "class=\"sk\">pulado</em></div>",
     "<div>Clicked “File”<em>done</em></div><div>Typed the list<em>done</em></div><div>Screen unchanged<em "
     "class=\"sk\">skipped</em></div>",
     "<div>Hizo clic en “Archivo”<em>hecho</em></div><div>Escribió la lista<em>hecho</em></div><div>Pantalla sin cambios<em "
     "class=\"sk\">omitido</em></div>"),
    ('<span class="eye r">Grátis</span>', '<span class="eye r">Free</span>', '<span class="eye r">Gratis</span>'),
    ("R$ 0", "$0", "0 €"),
    ("Usa a assinatura que você já tem.", "Runs on the plan you already have.", "Usa la suscripción que ya tienes."),
    ("ChatGPT ou Claude pelo CLI que você já usa, sem chave de API. Ou um modelo local com Ollama. Código aberto, sem "
     "conta.",
     "ChatGPT or Claude through the CLI you already use, no API key. Or a local model with Ollama. Open source, no account.",
     "ChatGPT o Claude con el CLI que ya usas, sin clave de API. O un modelo local con Ollama. Código abierto, sin cuenta."),
    # ---- the drop
    ("A gota mostra o que ele está fazendo.", "The drop shows what it is doing.", "La gota muestra lo que está haciendo."),
    ("Uma gota de mergulho ao lado do seu ponteiro, sempre à vista, com uma etiqueta que diz o passo e um botão para "
     "parar.",
     "A diver's drop next to your pointer, always in sight, with a tag that says the step and a button to stop.",
     "Una gota de buceo junto a tu puntero, siempre a la vista, con una etiqueta que dice el paso y un botón para "
     "detenerla."),
    ("A gota do Free Dive em oito estados: parada, flutua junto ao ponteiro; ouvindo, bolhas sobem com a voz; pensando, "
     "enche de água; mergulhando até o alvo, solta bolhas; clique, um respingo; esperando, âmbar, a água esvazia na "
     "contagem; erro, pinga uma vez e diz o motivo; pronto, sobe à tona com um check.",
     "The Free Dive drop in eight states: idle, it floats by the pointer; listening, bubbles rise with your voice; "
     "thinking, it fills with water; diving to the target, it leaves bubbles; click, a splash; waiting, amber, its water "
     "drains with the countdown; error, it drips once and says why; done, it comes up with a check.",
     "La gota de Free Dive en ocho estados: en reposo, flota junto al puntero; escuchando, suben burbujas con tu voz; "
     "pensando, se llena de agua; buceando hasta el objetivo, deja burbujas; clic, una salpicadura; esperando, ámbar, el "
     "agua se vacía con la cuenta atrás; error, gotea una vez y dice por qué; listo, sale a la superficie con un check."),
    ("Mergulha antes do clique", "Dives before the click", "Bucea antes del clic"),
    ("No modo Tela toda ela vai até o ponto, e só então ele clica. O seu ponteiro volta para onde estava.",
     "In Whole screen it goes to the spot, and only then clicks. Your pointer goes back where it was.",
     "En Pantalla completa va hasta el punto, y solo entonces hace clic. Tu puntero vuelve a donde estaba."),
    ("Bolhas e água", "Bubbles and water", "Burbujas y agua"),
    ("Bolhas sobem com a sua voz; a água sobe enquanto ele pensa e esvazia na contagem antes de enviar.",
     "Bubbles rise with your voice; water rises while it thinks and drains with the countdown before sending.",
     "Las burbujas suben con tu voz; el agua sube mientras piensa y se vacía con la cuenta atrás antes de enviar."),
    ("Invisível para a IA", "Invisible to the AI", "Invisible para la IA"),
    ("A gota, a barra e os desenhos ficam fora da captura de tela: o modelo nunca os vê nem clica neles.",
     "The drop, the bar and the drawings stay out of screen capture: the model never sees or clicks them.",
     "La gota, la barra y los dibujos quedan fuera de la captura de pantalla: el modelo nunca los ve ni hace clic en "
     "ellos."),
    # ---- modes (the switcher's words; app.js has the rest)
    ("Quatro jeitos de mergulhar.", "Four ways to dive.", "Cuatro formas de bucear."),
    ("Escolha quanto o Free Dive pode fazer, a cada pedido.", "Choose how much Free Dive may do, for each request.",
     "Elige cuánto puede hacer Free Dive, en cada pedido."),
    (">Simulação<", ">Dry run<", ">Simulación<"),
    (">No app<", ">In app<", ">En la app<"),
    (">Tela toda<", ">Whole screen<", ">Pantalla completa<"),
    (">Guia<", ">Guide<", ">Guía<"),
    ("Planeja cada clique e cada tecla e mostra tudo, sem tocar em nada.",
     "Plans every click and key and shows it all, touching nothing.",
     "Planifica cada clic y cada tecla y lo muestra todo, sin tocar nada."),
    (">Simulando<", ">Simulating<", ">Simulando<"),
    ('aria-label="Modos"', 'aria-label="Modes"', 'aria-label="Modos"'),
    # ---- privacy
    ("O que sai do seu computador.", "What leaves your computer.", "Lo que sale de tu computadora."),
    ("Só o necessário, só para o provedor que você escolheu. Sem telemetria.",
     "Only what is needed, only to the provider you chose. No telemetry.",
     "Solo lo necesario, solo al proveedor que elegiste. Sin telemetría."),
    ("Imagem da tela", "Screen image", "Imagen de la pantalla"),
    ("A tela inteira, ou só as janelas do app escolhido, para a sua assinatura ou chave.",
     "The whole screen, or only the chosen app's windows, to your plan or key.",
     "La pantalla completa, o solo las ventanas de la app elegida, a tu suscripción o clave."),
    ("vai ao provedor", "goes to the provider", "va al proveedor"),
    ("Seu pedido", "Your request", "Tu pedido"),
    ("O texto que você escreveu ou ditou, e a conversa dos últimos 15 minutos.",
     "The text you typed or said, and the conversation of the last 15 minutes.",
     "El texto que escribiste o dictaste, y la conversación de los últimos 15 minutos."),
    ("Sua voz", "Your voice", "Tu voz"),
    ("Por padrão, transcrita no próprio PC por um modelo aberto. Se você escolher a transcrição da OpenAI ou o Ao vivo "
     "com chave, o áudio vai para esse provedor.",
     "By default, transcribed on your own PC by an open model. If you choose OpenAI's transcription or Live with a key, "
     "the audio goes to that provider.",
     "Por defecto, se transcribe en tu propio PC con un modelo abierto. Si eliges la transcripción de OpenAI o el modo "
     "En vivo con clave, el audio va a ese proveedor."),
    ("fica no PC por padrão", "stays on the PC by default", "se queda en el PC por defecto"),
    ("Chaves de API", "API keys", "Claves de API"),
    ("Guardadas no Gerenciador de Credenciais do Windows.", "Kept in Windows Credential Manager.",
     "Guardadas en el Administrador de credenciales de Windows."),
    ("ficam no PC", "stay on the PC", "se quedan en el PC"),
    ("Chave da OpenAI salva", "OpenAI key saved", "Clave de OpenAI guardada"),
    ("As checagens de segurança mandam a ação e a imagem da tela para a OpenAI, antes de cliques e textos. Com Ollama ou "
     "Demonstração, a checagem fica no PC.",
     "Safety checks send the action and the screen image to OpenAI, before clicks and typing. With Ollama or Demo, the "
     "check stays on the PC.",
     "Las comprobaciones de seguridad envían la acción y la imagen de la pantalla a OpenAI, antes de clics y textos. Con "
     "Ollama o Demo, la comprobación se queda en el PC."),
    ("vai à OpenAI", "goes to OpenAI", "va a OpenAI"),
    # ---- install and footer
    ("Instale em minutos.", "Install in minutes.", "Instálalo en minutos."),
    ("Sem administrador. Atalho no Menu Iniciar e na Área de Trabalho.",
     "No administrator needed. A shortcut in the Start menu and on the desktop.",
     "Sin administrador. Acceso directo en el menú Inicio y en el escritorio."),
    ("# ferramentas, uma vez só", "# tools, once", "# herramientas, una sola vez"),
    ("Instala em %USERPROFILE%\\FreeDive", "Installs to %USERPROFILE%\\FreeDive", "Se instala en %USERPROFILE%\\FreeDive"),
    ("Copiar comandos", "Copy commands", "Copiar comandos"),
    ("compila o cliente nativo", "builds the native client", "compila el cliente nativo"),
    ("Build Tools com C++", "Build Tools with C++", "Build Tools con C++"),
    ("o linker da Microsoft", "Microsoft's linker", "el linker de Microsoft"),
    ("o Python do cérebro", "the brain's Python", "el Python del cerebro"),
    ("<span>Windows 10 e 11</span>", "<span>Windows 10 and 11</span>", "<span>Windows 10 y 11</span>"),
    ("Código aberto, licença MIT · freedive.run", "Open source, MIT license · freedive.run",
     "Código abierto, licencia MIT · freedive.run"),
    ("OpenAI, ChatGPT, Anthropic, Claude, Gemini, OpenRouter e Ollama são marcas dos seus donos. O Free Dive não é "
     "afiliado a eles.",
     "OpenAI, ChatGPT, Anthropic, Claude, Gemini, OpenRouter and Ollama are trademarks of their owners. Free Dive is not "
     "affiliated with them.",
     "OpenAI, ChatGPT, Anthropic, Claude, Gemini, OpenRouter y Ollama son marcas de sus dueños. Free Dive no está "
     "afiliado a ellos."),
]
