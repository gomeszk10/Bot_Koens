import discord
from discord.ext import commands
from discord import app_commands, SelectOption
import mercadopago
import asyncio
import io
import os
from dotenv import load_dotenv

load_dotenv()

# --- CONFIGURAÇÕES ---
TOKEN = os.getenv('DISCORD_TOKEN')
MP_ACCESS_TOKEN = os.getenv('MP_TOKEN')

ID_CARGO_NOTIFICACAO = 1432473550790328360
ID_CATEGORIA_VENDAS = 1461118171338772633
ID_CANAL_LOGS = 1461118526269030591
IDS_CARGOS_PERMITIDOS = [1431767318006071416, 1432473550790328360]

sdk = mercadopago.SDK(MP_ACCESS_TOKEN)

class TicketControl(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Atender Ticket", style=discord.ButtonStyle.success, emoji="🙋‍♂️", custom_id="btn_atender")
    async def atender_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        tem_permissao = any(role.id in IDS_CARGOS_PERMITIDOS for role in interaction.user.roles)
        
        if not tem_permissao:
            return await interaction.response.send_message("Apenas a Staff autorizada pode atender este ticket!", ephemeral=True)

        button.disabled = True
        button.label = f"Atendido por {interaction.user.display_name}"
        await interaction.response.edit_message(view=self)
        await interaction.channel.send(f"🔔 {interaction.user.mention} assumiu o seu atendimento!")

    @discord.ui.button(label="Fechar Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="btn_fechar")
    async def close_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Verifica permissão para fechar
        tem_permissao = any(role.id in IDS_CARGOS_PERMITIDOS for role in interaction.user.roles)
        if not tem_permissao:
            return await interaction.response.send_message("Apenas membros da Staff podem fechar este ticket.", ephemeral=True)

        await interaction.response.send_message("Gerando log e encerrando...")
        log_content = ""
        async for message in interaction.channel.history(limit=None, oldest_first=True):
            log_content += f"[{message.created_at.strftime('%d/%m/%Y %H:%M')}] {message.author}: {message.content}\n"
        
        log_file = discord.File(io.BytesIO(log_content.encode()), filename=f"log-{interaction.channel.name}.txt")
        log_channel = interaction.guild.get_channel(ID_CANAL_LOGS)
        if log_channel:
            await log_channel.send(content=f"Venda finalizada no canal {interaction.channel.name}", file=log_file)
        await interaction.channel.delete()

class MenuKoens(discord.ui.Select):
    def __init__(self):
        options = [
            SelectOption(label="5 Milhões de Koens", description="R$ 22,50 -- Cada 1KK | R$ 4,50 → R$ 22,50", emoji="💰", value="22.50|5 Milhões de Koens"),
            SelectOption(label="10 Milhões de Koens", description="R$ 45,00 -- Cada 1KK | R$ 4,50 → R$ 45,00", emoji="💰", value="45.00|10 Milhões de Koens"),
            SelectOption(label="20 Milhões de Koens", description="R$ 90,00 -- Cada 1KK | R$ 4,50 → R$ 90,00", emoji="💰", value="90.00|20 Milhões de Koens"),
            SelectOption(label="30 Milhões de Koens", description="R$ 135,00 -- Cada 1KK | R$ 4,50 → R$ 135,00", emoji="💰", value="135.00|30 Milhões de Koens"),
            SelectOption(label="50 Milhões de Koens", description="R$ 210,00 -- Cada 1KK | R$ 4,20 → R$ 210,00", emoji="💰", value="210.00|50 Milhões de Koens"),
            SelectOption(label="100 Milhões de Koens", description="R$ 400,00 -- Cada 1KK | R$ 4,00 → R$ 400,00", emoji="💰", value="400.00|100 Milhões de Koens"),
        ]
        super().__init__(placeholder="Selecione o pacote desejado...", options=options, custom_id="menu_vendas_mp")

    async def callback(self, interaction: discord.Interaction):
        valor, produto = self.values[0].split('|')
        await interaction.response.send_message(f"Gerando Pix para **{produto}**... Aguarde.", ephemeral=True)

        user_email = f"{interaction.user.id}@discord.com" 
        
        payment_data = {
            "transaction_amount": float(valor),
            "description": f"Koens Arena Breakout - {produto}",
            "payment_method_id": "pix",
            "payer": {
                "email": user_email,
                "first_name": interaction.user.display_name,
                "last_name": "DiscordUser" 
            }
        }
        
        try:
            result = sdk.payment().create(payment_data)
            payment = result["response"]

            if result["status"] >= 400:
                return await interaction.followup.send(f"Erro na API: {payment.get('message', 'Falha na autenticação')}", ephemeral=True)

            pix_copia_cola = payment["point_of_interaction"]["transaction_data"]["qr_code"]
            payment_id = payment["id"]

            # Embed de Pagamento com instruções para o cliente
            embed_pagamento = discord.Embed(
                title="💠 Pagamento Gerado", 
                description="Siga as instruções abaixo para completar sua compra.",
                color=discord.Color.yellow()
            )
            embed_pagamento.add_field(name="📦 Produto", value=produto, inline=True)
            embed_pagamento.add_field(name="💰 Valor", value=f"R$ {valor}", inline=True)
            embed_pagamento.add_field(
                name="⏳ Validade", 
                value="Este código expira em **10 minutos**.", 
                inline=False
            )
            embed_pagamento.add_field(
                name="🔗 Pix Copia e Cola", 
                value=f"```{pix_copia_cola}```", 
                inline=False
            )
            embed_pagamento.set_footer(text="Após o pagamento, o seu canal de entrega será criado automaticamente.")
            
            await interaction.edit_original_response(content=None, embed=embed_pagamento)

            for _ in range(60): 
                await asyncio.sleep(10)
                check = sdk.payment().get(payment_id)
                status = check["response"].get("status")

                if status == "approved":
                    await self.abrir_ticket(interaction, produto)
                    return
                elif status in ["cancelled", "rejected"]:
                    return await interaction.followup.send("Pagamento cancelado ou recusado.", ephemeral=True)
            
            await interaction.followup.send("Tempo limite esgotado.", ephemeral=True)

        except Exception as e:
            await interaction.followup.send("Ocorreu um erro interno ao processar o pagamento.", ephemeral=True)

    async def abrir_ticket(self, interaction, produto):
        guild = interaction.guild
        user = interaction.user
        category = guild.get_channel(ID_CATEGORIA_VENDAS)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        channel = await guild.create_text_channel(name=f"pago-{user.name}", category=category, overwrites=overwrites)
        
        embed_venda = discord.Embed(
            title="✅ Pagamento Confirmado!", 
            description=f"Olá {user.mention}, seu pagamento foi recebido com sucesso.",
            color=discord.Color.green()
        )
        embed_venda.add_field(name="🛒 Produto", value=produto, inline=True)
        embed_venda.add_field(
            name="📢 Próximo Passo", 
            value="Aguarde um momento. Nossa equipe já foi notificada e em breve um vendedor irá te atender para realizar a entrega.", 
            inline=False
        )
        embed_venda.set_footer(text="Máfia Koens ")
        
        mentions = " ".join([f"<@&{id_role}>" for id_role in IDS_CARGOS_PERMITIDOS])
        await channel.send(content=f"{user.mention} | <@&{ID_CARGO_NOTIFICACAO}>", embed=embed_venda, view=TicketControl())
        
        try:
            await user.send(f"O seu pagamento foi aprovado! Canal de entrega: {channel.mention}")
        except:
            pass

class BotVendas(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        self.add_view(PainelView())
        self.add_view(TicketControl())
        await self.tree.sync()
        print(f"✅ Bot Online: {self.user}")

class PainelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(MenuKoens())

bot = BotVendas()

@bot.tree.command(name="postar_vendas", description="Posta o painel de vendas")
@app_commands.checks.has_any_role(*IDS_CARGOS_PERMITIDOS) 
async def postar_vendas(interaction: discord.Interaction):
    embed = discord.Embed(title="MÁFIA KOENS", description="Escolha o pacote abaixo.", color=discord.Color.blue())
    # Banner do anúncio
    embed.set_image(url="https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/2073620/ac7dac1d370e242fc66801dd39441fd68a8ab001/capsule_616x353.jpg?t=1767944253")
    
    await interaction.channel.send(embed=embed, view=PainelView())
    await interaction.response.send_message("Painel enviado!", ephemeral=True)

@postar_vendas.error
async def postar_vendas_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.errors.MissingAnyRole):
        await interaction.response.send_message("Você não tem permissão para usar este comando.", ephemeral=True)

bot.run(TOKEN)