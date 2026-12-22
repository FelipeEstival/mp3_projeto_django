# Django MP3 Downloader

Aplicação web em Django para baixar o áudio de vídeos do YouTube, reproduzir diretamente no navegador e fazer o download do arquivo com o nome baseado no título do vídeo.

## Pré-requisitos

* **Python 3.10+** instalado
* **pip** instalado

## Como rodar em ambiente local

### 1. Clonar o repositório e entrar na pasta do projeto

```bash
git clone https://github.com/FelipeEstival/mp3_projeto_django.git
cd mp3_projeto_django
```

### 2. Criar e ativar o ambiente virtual

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows (Prompt de Comando / PowerShell):**
```bash
python -m venv venv
venv\Scripts\activate
```

### 3. Instalar as dependências

```bash
pip install -r requirements.txt
```

### 4. Executar as migrações do banco de dados

```bash
cd myproject
python manage.py migrate
```

### 5. Iniciar o servidor de desenvolvimento

```bash
python manage.py runserver
```

Acesse no navegador: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)

## Executar os testes automatizados

Com o ambiente virtual ativado e dentro da pasta `myproject/`:

```bash
python manage.py test
```

## Referências

* [1] Bootstrap. *Bootstrap 5 Documentation*. Disponível em: <https://getbootstrap.com/>.
* [2] Django Software Foundation. *Django Documentation*. Disponível em: <https://docs.djangoproject.com/>.
* [3] Python Software Foundation. *Python Programming Language*. Disponível em: <https://www.python.org/>.
* [4] Pytubefix. *Pytubefix Documentation*. Disponível em: <https://github.com/pytubefix/pytubefix>.
* [5] Font Awesome. *Icons & Toolkit*. Disponível em: <https://fontawesome.com/>.
* [6] Felipe Estival. *Repositório Oficial do Projeto MP3 Django*. Disponível em: <https://github.com/FelipeEstival/mp3_projeto_django>.
