# Grok Bot no WhatsApp: guia de ativação

## 1. Conta de desenvolvedor da Meta (grátis)
1. Acesse developers.facebook.com e entre com seu Facebook.
2. "Meus apps" > "Criar app" > tipo **Empresa** (Business).
3. No painel do app, adicione o produto **WhatsApp**.
4. Em "WhatsApp > Configuração da API" você verá:
   - o **número de teste** da Meta;
   - o **ID do número de telefone** (WHATSAPP_PHONE_NUMBER_ID);
   - um **token temporário** (WHATSAPP_TOKEN, vale 24h; depois criamos um permanente).
5. Em "Para", cadastre o seu celular como destinatário de teste.

## 2. Servidor (Render)
1. Crie conta em render.com e conecte o GitHub.
2. "New > Blueprint" e escolha este repositório (usa o `render.yaml`).
3. Preencha as variáveis: token, ID do número, uma senha inventada em
   WHATSAPP_VERIFY_TOKEN, a chave do Grok em XAI_API_KEY e os números a
   ignorar em NUMEROS_IGNORADOS (separados por vírgula, com 55 + DDD).
4. Anote o endereço do serviço, ex.: https://grok-bot-whatsapp.onrender.com

## 3. Ligar a Meta ao servidor
1. Na Meta: "WhatsApp > Configuração > Webhook" > Editar.
2. URL de callback: `https://SEU-ENDERECO.onrender.com/webhook`
3. Token de verificação: a mesma senha de WHATSAPP_VERIFY_TOKEN.
4. Assine o campo **messages** (e **smb_message_echoes** na coexistência).
5. Mande "Oi" do seu celular para o número de teste.

## 4. Produção (coexistência)
Ative a coexistência do seu número WhatsApp Business (pela Meta ou por um
parceiro oficial). Depois só troque WHATSAPP_TOKEN e WHATSAPP_PHONE_NUMBER_ID
no Render. O código é o mesmo.

## Regras do bot
- Só responde quem escreveu; nunca inicia conversa.
- Avisa que é atendimento automático e faz apenas triagem
  (nome, cidade e relato), sem parecer jurídico nem valores.
- Ignora os números de NUMEROS_IGNORADOS.
- Se você responder pelo app, ele fica em silêncio na conversa por 4 horas.
- Opcional: SO_FORA_DO_EXPEDIENTE=1 para responder só fora do horário (seg-sex 9h-18h).
