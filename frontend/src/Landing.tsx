import { useState, type ReactNode } from "react";
import { Icon } from "./Icon";

function MangoBlocks() {
  const cubes = [
    [230, 150, 1, "green"],
    [375, 235, 0.85, "mint"],
    [170, 310, 1.1, "mint"],
    [325, 370, 1.05, "green"],
    [480, 370, 0.7, "amber"],
    [90, 450, 0.8, "green"],
    [250, 500, 0.85, "mint"],
    [400, 530, 0.75, "green"],
  ];
  return (
    <svg viewBox="0 0 600 680" className="mango-blocks" aria-hidden="true">
      <defs>
        <linearGradient id="cube-green" x1="0" x2="1" y2="1">
          <stop stopColor="#18b779" />
          <stop offset="1" stopColor="#65e9a2" />
        </linearGradient>
        <linearGradient id="cube-mint" x1="0" x2="1" y2="1">
          <stop stopColor="#82e6c8" />
          <stop offset="1" stopColor="#d2ffe4" />
        </linearGradient>
        <linearGradient id="cube-amber" x1="0" x2="1" y2="1">
          <stop stopColor="#ffb347" />
          <stop offset="1" stopColor="#ffe09a" />
        </linearGradient>
        <filter id="cube-shadow" x="-50%" y="-50%" width="200%" height="220%">
          <feDropShadow
            dx="0"
            dy="17"
            stdDeviation="15"
            floodColor="#29664c"
            floodOpacity=".13"
          />
        </filter>
      </defs>
      {cubes.map(([x, y, s, color], i) => (
        <g
          key={i}
          transform={`translate(${x} ${y}) scale(${s})`}
          filter="url(#cube-shadow)"
        >
          <path
            d="M0-75 Q8-79 16-75 L77-40 Q85-36 85-26 V42 Q85 50 77 55 L16 90 Q8 94 0 90 L-61 55 Q-69 50-69 42 V-26 Q-69-36-61-40Z"
            fill={`url(#cube-${color})`}
          />
          <path d="M8 9 L-69-35 L8-79 L85-35Z" fill="#fff" opacity=".24" />
          <path d="M8 9 L85-35 V48 L8 94Z" fill="#005639" opacity=".15" />
          <path d="M8 9V91" stroke="#fff" strokeOpacity=".25" />
          {i === 0 && (
            <text
              x="-48"
              y="31"
              fill="white"
              fontSize="52"
              fontFamily="sans-serif"
              fontWeight="800"
              transform="skewY(29)"
            >
              m
            </text>
          )}
        </g>
      ))}
    </svg>
  );
}

export function Landing({ children }: { children: ReactNode }) {
  const steps = [
    [
      "План",
      "issues",
      "Большая идея начинается с ясной задачи.",
      "Создайте issue с контекстом и критериями проверки. Подготовьте план вместе с AI.",
      "01 / PLAN",
    ],
    [
      "Код",
      "code",
      "Контекст для следующего хорошего решения.",
      "Выберите файлы, ветку и бюджет. Задавайте вопросы и продолжайте разговор с историей.",
      "02 / CODE",
    ],
    [
      "Ревью",
      "reviews",
      "Обсудите изменение до следующего коммита.",
      "Откройте diff, связанные PR и проверки. Отправьте замечание или решение по текущей версии.",
      "03 / REVIEW",
    ],
    [
      "Безопасность",
      "shield",
      "Находки, которые можно проверить.",
      "Запустите локальный поиск сигнатур секретов и опасного кода. Получите пути, строки и рекомендации.",
      "04 / SECURE",
    ],
    [
      "Проверки",
      "check",
      "Результат, за которым стоит запуск.",
      "Сверяйте SHA, команду, код завершения и журнал тестов. Скачивайте артефакты выполненной проверки.",
      "05 / VERIFY",
    ],
  ];
  const [step, setStep] = useState(0);
  return (
    <div className="landing">
      <header className="landing-nav">
        <a className="brand" href="#">
          <span className="brand-mark">m</span>Mango{" "}
          <span className="brand-code">Code</span>
        </a>
        <nav aria-label="О платформе">
          <a href="#platform">Платформа</a>
          <a href="#workflow">Как это работает</a>
          <a href="#deployment">Для вас</a>
          <a className="secondary" href="#signin">
            Войти <span aria-hidden="true">↗</span>
          </a>
        </nav>
      </header>
      <section className="landing-hero">
        <div className="release-pill">
          <span className="live-dot" /> Ваш код. Ваша команда. Ваш сервер.{" "}
          <Icon name="branch" size={16} />
        </div>
        <h1>
          Большие идеи.
          <br />
          <span>Следующий коммит.</span>
        </h1>
        <p>
          Код, AI-сессии и проверенные изменения.
          <br />
          Одно пространство, чтобы создавать вместе.
        </p>
        <div className="hero-actions">
          <a href="#signin" className="primary">
            Открыть пространство <span aria-hidden="true">↗</span>
          </a>
          <a href="#platform" className="secondary">
            Посмотреть возможности <span aria-hidden="true">↓</span>
          </a>
        </div>
        <div className="hero-caption">SELF-HOSTED · GIT · AI · CI</div>
      </section>
      <section
        className="landing-demo grid-paper"
        id="workflow"
        aria-label="Пример рабочего процесса"
      >
        <div className="pixel-ribbon" aria-hidden="true" />
        <div className="demo-caption">
          <span>ОТ ЗАДАЧИ К ИЗМЕНЕНИЮ</span>
          <span>Схема рабочего процесса / 01</span>
        </div>
        <div className="demo-workspace">
          <aside>
            <span className="brand">
              <span className="brand-mark">m</span>workspace
            </span>
            <div>
              <Icon name="projects" /> Проекты
            </div>
            <div className="demo-active">
              <Icon name="spark" /> AI-сессии
            </div>
            <div>
              <Icon name="branch" /> Pull requests
            </div>
            <div>
              <Icon name="check" /> Проверки
            </div>
            <div>
              <Icon name="shield" /> Безопасность
            </div>
            <small>СОЗДАВАЙТЕ В СВОЁМ ТЕМПЕ</small>
          </aside>
          <div className="demo-conversation">
            <div className="demo-toolbar">
              <Icon name="branch" size={16} /> feature / your-next-idea{" "}
              <span>Пример</span>
            </div>
            <div className="demo-message">
              Помоги разобраться в коде
              <br />и подготовить исправление.
            </div>
            <div className="demo-answer">
              <span className="ai-mark">m</span>
              <div>
                <strong>Сначала контекст. Затем изменение.</strong>
                <p>
                  Выберите файлы, проверьте предложение
                  <br />и запустите тесты на точной версии кода.
                </p>
                <div className="code-preview">
                  <span>01</span> идея
                  <br />
                  <span>02</span> <b>→</b> изменение
                  <br />
                  <span>03</span> <b>→</b> ревью
                </div>
              </div>
            </div>
            <div className="demo-input">
              Что создадим дальше?<span>↑</span>
            </div>
          </div>
          <div className="demo-evidence">
            <span className="eyebrow">КАЖДЫЙ ШАГ НА ВИДУ</span>
            {[
              ["code", "Контекст", "Выбранные файлы и commit"],
              ["branch", "Изменения", "Diff и обсуждение PR"],
              ["check", "Проверки", "Вывод тестов и артефакты"],
            ].map(([icon, title, body]) => (
              <div key={title}>
                <Icon name={icon} />
                <strong>{title}</strong>
                <p>{body}</p>
              </div>
            ))}
            <small>
              Результат AI и результат тестов
              <br />
              отображаются отдельно.
            </small>
          </div>
        </div>
      </section>
      <section className="platform-section" id="platform">
        <span className="eyebrow">MANGO CODE / ПЛАТФОРМА</span>
        <h2>
          Всё связано.
          <br />
          <span className="muted">Всё рядом с кодом.</span>
        </h2>
        <div className="platform-grid">
          {[
            [
              "branch",
              "Репозитории и ревью",
              "Просматривайте код, сравнивайте изменения, обсуждайте pull requests и связанные ветки.",
              "mint",
            ],
            [
              "spark",
              "AI, который знает контекст",
              "Продолжайте сессии с историей, выбирайте файлы и управляйте бюджетом каждого запроса.",
              "lilac",
            ],
            [
              "check",
              "Проверки без догадок",
              "Команды, журналы и результаты для конкретного SHA. Неизвестный результат не становится зелёной галочкой.",
              "blue",
            ],
            [
              "shield",
              "Безопасность на виду",
              "Ищите сигнатуры секретов и опасные конструкции. Видьте границы проверки и рекомендации по каждой находке.",
              "peach",
            ],
          ].map(([icon, title, body, color], i) => (
            <article className={"platform-card " + color} key={title}>
              <div className="feature-art grid-paper">
                <Icon name={icon} size={52} />
                <span>0{i + 1}</span>
                <div className="feature-line" />
              </div>
              <h3>{title}</h3>
              <p>{body}</p>
              <a href="#signin">
                Открыть в пространстве <span aria-hidden="true">↗</span>
              </a>
            </article>
          ))}
        </div>
      </section>
      <section className="workflow-section" aria-label="Этапы работы">
        <div
          className="workflow-tabs"
          role="tablist"
          aria-label="Рабочий процесс"
        >
          {steps.map(([title], i) => (
            <button
              key={title}
              role="tab"
              id={"step-" + i}
              aria-selected={step === i}
              aria-controls="workflow-panel"
              tabIndex={step === i ? 0 : -1}
              onKeyDown={(e) => {
                if (
                  ["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key)
                ) {
                  e.preventDefault();
                  const next =
                    e.key === "Home"
                      ? 0
                      : e.key === "End"
                        ? 4
                        : (step + (e.key === "ArrowRight" ? 1 : 4)) % 5;
                  setStep(next);
                  document.getElementById("step-" + next)?.focus();
                }
              }}
              onClick={() => setStep(i)}
            >
              {title}
            </button>
          ))}
        </div>
        <div
          className="workflow-panel"
          id="workflow-panel"
          role="tabpanel"
          aria-labelledby={"step-" + step}
        >
          <div>
            <span className="eyebrow">{steps[step][4]}</span>
            <h2>{steps[step][2]}</h2>
            <p>{steps[step][3]}</p>
            <a className="text-link" href="#signin">
              Начать в Mango Code ↗
            </a>
          </div>
          <div className="workflow-art grid-paper" aria-hidden="true">
            <span className="workflow-number">0{step + 1}</span>
            <Icon name={steps[step][1]} size={76} />
            <div className="pixel-ribbon" />
          </div>
        </div>
      </section>
      <section className="landing-resources" id="resources">
        <div>
          <span className="eyebrow">MANGO / СОЗДАВАЙТЕ ВМЕСТЕ</span>
          <h2>
            Ваш процесс.
            <br />
            Ваше пространство.
          </h2>
          <p>
            Начните с репозитория. Двигайтесь от вопроса к изменению — с
            контекстом, обсуждением и проверками рядом.
          </p>
          <a className="primary" href="#signin">
            Открыть Mango Code ↗
          </a>
        </div>
        <div className="mango-mosaic" aria-hidden="true">
          {Array.from({ length: 24 }, (_, i) => (
            <span className={"mosaic-cell cell-" + i} key={i}>
              {i === 10 ? (
                <b className="mosaic-mango">
                  m<i />
                </b>
              ) : (
                  {
                    4: "shield",
                    8: "code",
                    15: "branch",
                    19: "check",
                  } as Record<number, string>
                )[i] ? (
                <Icon
                  name={
                    (
                      {
                        4: "shield",
                        8: "code",
                        15: "branch",
                        19: "check",
                      } as Record<number, string>
                    )[i]
                  }
                  size={30}
                />
              ) : null}
            </span>
          ))}
        </div>
      </section>
      <section className="learning-section">
        <div className="learning-copy">
          <span className="eyebrow">MANGO / МАТЕРИАЛЫ</span>
          <h2>
            Изучайте.
            <br />
            Пробуйте.
            <br />
            Создавайте.
          </h2>
          <p>
            Инструкции и исходный код — от первого запуска до работы своей
            команды.
          </p>
          <div className="resource-links">
            <a
              href="https://github.com/andrk774/mango-code#readme"
              target="_blank"
              rel="noreferrer"
            >
              <Icon name="code" />
              <span>
                Руководство по запуску
                <small>Установка, конфигурация и работа с проектом</small>
              </span>
              ↗
            </a>
            <a
              href="https://github.com/andrk774/mango-code"
              target="_blank"
              rel="noreferrer"
            >
              <Icon name="branch" />
              <span>
                Исходный код<small>Изучите проект и предложите улучшение</small>
              </span>
              ↗
            </a>
          </div>
        </div>
        <div className="learning-art">
          <MangoBlocks />
        </div>
      </section>
      <section className="deployment-section" id="deployment">
        <div className="deployment-heading">
          <span className="eyebrow">ОДНА ПЛАТФОРМА / ВАШ СПОСОБ РАБОТЫ</span>
          <h2>
            Начните с того,
            <br />
            что важно вам.
          </h2>
          <p>
            От личного проекта до общего пространства команды.
            <br />
            Выберите вариант размещения и откройте инструкцию.
          </p>
        </div>
        <div className="deployment-cards">
          {[
            {
              icon: "code",
              name: "Локально",
              tag: "НА ВАШЕМ КОМПЬЮТЕРЕ",
              description: "Для личных проектов и знакомства с Mango.",
              features: [
                "Репозитории и просмотр кода",
                "AI-сессии со своим провайдером",
                "Проверки через локальный runner",
              ],
              action: "Начать работу",
              href: "#signin",
            },
            {
              icon: "users",
              name: "Команда",
              tag: "СОВМЕСТНАЯ РАЗРАБОТКА",
              description: "Общий контекст, задачи и обсуждение изменений.",
              features: [
                "Пользователи и права проекта",
                "Issues и ревью pull requests",
                "История задач и расходы AI",
              ],
              action: "Настроить команду",
              href: "https://github.com/andrk774/mango-code/blob/main/docs/GUIDE_RU.md",
            },
            {
              icon: "shield",
              name: "Свой сервер",
              tag: "ПОД ВАШИМ УПРАВЛЕНИЕМ",
              description: "Развёртывание на вашей инфраструктуре.",
              features: [
                "Свой домен и HTTPS",
                "Конфигурация и резервные копии",
                "Собственные лимиты и секреты",
              ],
              action: "Инструкция по развёртыванию",
              href: "https://github.com/andrk774/mango-code/blob/main/docs/RUNNING_MODES_RU.md",
            },
          ].map((card) => (
            <article className="deployment-card" key={card.name}>
              <span className="deployment-tag">{card.tag}</span>
              <Icon name={card.icon} size={29} />
              <h3>{card.name}</h3>
              <p>{card.description}</p>
              <ul>
                {card.features.map((feature) => (
                  <li key={feature}>
                    <Icon name="check" size={15} />
                    {feature}
                  </li>
                ))}
              </ul>
              <a
                className={card.name === "Команда" ? "primary" : "secondary"}
                href={card.href}
                {...(card.href.startsWith("https:")
                  ? { target: "_blank", rel: "noreferrer" }
                  : {})}
              >
                {card.action} ↗
              </a>
            </article>
          ))}
        </div>
        <p className="deployment-note">
          Это варианты использования, а не платные подписки. AI-запросы
          оплачиваются вашему провайдеру; ресурсы сервера и его обслуживание вы
          выбираете самостоятельно.
        </p>
      </section>
      <section className="landing-signin grid-paper" id="signin">
        {children}
      </section>
      <footer className="landing-footer">
        <span className="brand">
          <span className="brand-mark">m</span>Mango Code
        </span>
        <span>Следующая хорошая идея — ваша.</span>
        <a href="#">Наверх ↑</a>
      </footer>
    </div>
  );
}
