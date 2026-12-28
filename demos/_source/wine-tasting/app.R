#
# This is a Shiny web application. You can run the application by clicking
# the 'Run App' button above.
#
# A blind tasting of three Cabernets by four people (December 2026), used to illustrate hypothesis testing.
#
options(scipen=999)

library(shiny)
library(ggplot2)
library(shinythemes)
library(markdown)

alpha = 0.05
red = "#722F37"

# The wines, from most to least expensive. Prices are estimates.
wines = c("Caymus", "Method", "Bay Bridge")

# Each taster's ranking, from "most expensive" to "least expensive"
rankings = list(A = c("Method", "Caymus", "Bay Bridge"),
                B = c("Caymus", "Bay Bridge", "Method"),
                C = c("Bay Bridge", "Caymus", "Method"),
                D = c("Caymus", "Bay Bridge", "Method"))
nTasters = length(rankings)

# The six orders a taster could write down
orders = list(c(1,2,3), c(1,3,2), c(2,1,3), c(2,3,1), c(3,1,2), c(3,2,1))
orders = lapply(orders, function(o) wines[o])

# Three ways to score one taster's ranking. max is the best score one taster can get.
pairs_right = function(r) {
    place = match(wines, r)
    sum(place[1] < place[2], place[1] < place[3], place[2] < place[3])
}
measures = list(
    pairs = list(score = pairs_right, max = 3, label = "pairs in the right order"),
    positions = list(score = function(r) sum(r == wines), max = 3, label = "wines in the right position"),
    top = list(score = function(r) sum(r[1] == wines[1]), max = 1, label = "tasters who picked out the most expensive wine")
)

# Probability of each score (0 to max) for one taster who guesses: every order is equally likely
guess_dist = function(m) tabulate(sapply(orders, m$score) + 1, nbins = m$max + 1)/length(orders)

# Probability of each total score for n independent tasters
total_dist = function(one, n) {
    total = 1
    for (i in seq_len(n)) {
        new = numeric(length(total) + length(one) - 1)
        for (j in seq_along(one)) {
            at = seq_along(total) + j - 1
            new[at] = new[at] + total*one[j]
        }
        total = new
    }
    total
}

# Chance of a total of at least k. The small tolerance in the cutoff below guards against rounding error.
upper_tail = function(dist, k) sum(dist[seq_along(dist) - 1 >= k])

# Smallest total that is significant at the 5% level. NA if even a perfect score is not.
cutoff = function(dist) {
    tails = rev(cumsum(rev(dist)))
    k = which(tails <= alpha + 1e-12)
    if (length(k) == 0) NA else k[1] - 1
}

# A share `skill` of tasters always gets the order right; the rest guess
skill_dist = function(skill) (1 - skill)*guess_dist(measures$pairs) + skill*c(0, 0, 0, 1)

power_calc = function(n, skill) {
    null = total_dist(guess_dist(measures$pairs), n)
    alt = total_dist(skill_dist(skill), n)
    k = cutoff(null)
    list(null = null, alt = alt, cutoff = k, power = if (is.na(k)) 0 else upper_tail(alt, k))
}

percent = function(x, digits = 1) paste0(formatC(x*100, format = "f", digits = digits), "%")
percent_axis = function(b) paste0(round(b*100, 1), "%")

plotTheme = theme_bw() +
    theme(axis.text = element_text(size=12, color="black"),
          plot.title = element_text(color="black", size=16, face="bold"),
          plot.subtitle = element_text(size=13),
          axis.title = element_text(color="black", size=13, face="bold"),
          legend.position = "bottom", legend.text = element_text(size=13))

# A ranking table with correct positions in bold
ranking_table = function(rows, labels, first) {
    cells = function(r) lapply(1:3, function(i)
        tags$td(if (r[i] == wines[i]) tags$b(style = paste0("color:", red), r[i]) else r[i]))
    tags$table(class = "table",
        tags$thead(tags$tr(lapply(c(first, "1st", "2nd", "3rd", "Pairs right"), tags$th))),
        tags$tbody(lapply(seq_along(rows), function(i)
            tags$tr(tags$td(labels[i]), cells(rows[[i]]), tags$td(paste(pairs_right(rows[[i]]), "of 3"))))))
}

# Define UI
ui <- fluidPage(

    theme = shinytheme("paper"),

    # Keep the page from stretching on wide screens
    style = "max-width: 1200px;",

    # Application title
    titlePanel("Can You Taste the Price?"),
    tabsetPanel(

        tabPanel("The Tasting", br(),
                 withMathJax(includeMarkdown("tasting_text.Rmd")),
                 fluidRow(
                     column(6, h4("What the tasters wrote"),
                            ranking_table(rankings, names(rankings), "Taster"),
                            p("Bold: the wine is in its correct position.")),
                     column(6, h4("The six rankings a guesser could write"),
                            ranking_table(orders, 1:6, "Ranking"))
                 )
        ),

        tabPanel("Could It Be Luck?", br(),
                 withMathJax(includeMarkdown("luck_text.Rmd")),
                 fluidRow(
                     column(4,
                            selectInput("measure", "Count the number of:", width = "100%",
                                        choices = c("Pairs in the right order" = "pairs",
                                                    "Wines in the right position" = "positions",
                                                    "Tasters who found the most expensive wine" = "top")),
                            sliderInput("k", "The group's score:", min = 0, max = 12, value = 7, step = 1, ticks = FALSE, width = "100%"),
                            p("Simulate tastings by four guessers:"),
                            actionButton("sim1", "1"), actionButton("sim100", "100"),
                            actionButton("sim10000", "10,000"), actionButton("reset", "Clear"),
                            br(), br(),
                            htmlOutput("luckText")),
                     column(8, plotOutput("luckPlot", height = "auto"))
                 )
        ),

        tabPanel("More Tasters", br(),
                 withMathJax(includeMarkdown("power_text.Rmd")),
                 fluidRow(
                     column(6, sliderInput("n", "Number of tasters:", min = 1, max = 60, value = 4, step = 1, width = "100%")),
                     column(6, sliderInput("skill", "Share of tasters who can truly tell:", min = 0, max = 100, value = 30,
                                           step = 5, post = "%", width = "100%"))
                 ),
                 htmlOutput("powerText"),
                 fluidRow(
                     column(6, plotOutput("distPlot", height = "auto")),
                     column(6, plotOutput("curvePlot", height = "auto"))
                 )
        )
    )
)

# Define server logic
server <- function(input, output, session) {

    # Set each plot's height from its width, so that its proportions never change
    plot_height <- function(id, ratio) function() {
        width = session$clientData[[paste0("output_", id, "_width")]]
        if (is.null(width) || width == 0) 300 else width * ratio
    }

    # ---- Could It Be Luck? ----

    measure <- reactive(measures[[input$measure]])
    nullDist <- reactive(total_dist(guess_dist(measure()), nTasters))
    observed <- reactive(sum(sapply(rankings, measure()$score)))

    # Number of simulated tastings with each total score
    simCounts <- reactiveVal(numeric(13))

    observeEvent(input$measure, {
        top = measure()$max*nTasters
        simCounts(numeric(top + 1))
        updateSliderInput(session, "k", max = top, value = observed())
    })
    observeEvent(input$reset, simCounts(numeric(measure()$max*nTasters + 1)))

    simulate <- function(times) {
        scores = sapply(orders, measure()$score)
        draws = matrix(sample(scores, nTasters*times, replace = TRUE), nTasters)
        simCounts(simCounts() + tabulate(colSums(draws) + 1, nbins = measure()$max*nTasters + 1))
    }
    observeEvent(input$sim1, simulate(1))
    observeEvent(input$sim100, simulate(100))
    observeEvent(input$sim10000, simulate(10000))

    output$luckText <- renderText({
        p = upper_tail(nullDist(), input$k)
        sims = simCounts()
        paste0("<h4>p-value: ", formatC(p, format = "f", digits = 3), "</h4>",
               "<p>Four guessers would score ", input$k, " or more ", percent(p), " of the time. ",
               if (p <= alpha) "That is rare enough to <b>reject</b> the null hypothesis at the 5% level."
               else "We <b>cannot reject</b> the null hypothesis at the 5% level.", "</p>",
               if (input$k == observed()) "<p>This is the score the group actually got.</p>"
               else paste0("<p>The group actually scored ", observed(), ".</p>"),
               if (sum(sims) > 0) paste0("<p>In your simulations: ", format(sum(sims[seq_along(sims) - 1 >= input$k]), big.mark = ","),
                                         " of ", format(sum(sims), big.mark = ","), " (", percent(upper_tail(sims, input$k)/sum(sims)), ").</p>"))
    })

    output$luckPlot <- renderPlot({
        sims = simCounts()
        dist = nullDist()
        req(length(sims) == length(dist))
        simulated = sum(sims) > 0
        data = data.frame(score = seq_along(dist) - 1, exact = dist)
        data$share = if (simulated) sims/sum(sims) else dist
        data$tail = data$score >= input$k

        plot = ggplot(data, aes(score, share, fill = tail)) + geom_col(width = 0.85) +
            scale_fill_manual(values = c("TRUE" = red, "FALSE" = "grey75"), guide = "none") +
            scale_x_continuous(breaks = data$score) +
            scale_y_continuous(labels = percent_axis) +
            labs(title = "Scores of Four Tasters Who Are Only Guessing",
                 subtitle = paste0("Red: ", input$k, " or more",
                                   if (simulated) paste0(". Bars: ", format(sum(sims), big.mark = ","),
                                                         " simulated tastings. Dots: exact probabilities") else ""),
                 x = paste0("Number of ", measure()$label), y = "Share of tastings") + plotTheme
        if (simulated) plot = plot + geom_point(aes(y = exact), size = 3, show.legend = FALSE)
        plot
    }, height = plot_height("luckPlot", 0.55))

    # ---- More Tasters ----

    results <- reactive(power_calc(input$n, input$skill/100))

    output$powerText <- renderText({
        r = results()
        total = 3*input$n
        paste0("<h4>", if (is.na(r$cutoff)) "Even a perfect score would not be significant."
               else paste0("Significant at ", r$cutoff, " or more of ", total, " pairs. ",
                           if (input$skill == 0) "Chance of a false positive: " else "Power: ", percent(r$power)), "</h4>")
    })

    output$distPlot <- renderPlot({
        r = results()
        total = 3*input$n
        groups = c("Everyone guesses", "Some can tell")
        data = data.frame(share = rep((0:total)/total, 2), prob = c(r$null, r$alt),
                          group = factor(rep(groups, each = total + 1), levels = groups))

        plot = ggplot(data, aes(share, prob, fill = group)) +
            geom_col(position = "identity", alpha = 0.6, width = 0.9/total) +
            scale_fill_manual(name = NULL, values = setNames(c("grey55", red), groups)) +
            scale_x_continuous(labels = percent_axis) + scale_y_continuous(labels = percent_axis) +
            labs(title = "What the Tasting Might Show",
                 subtitle = if (is.na(r$cutoff)) "No score is significant" else "Right of the dotted line: significant at the 5% level",
                 x = "Pairs in the right order", y = "Probability") + plotTheme
        if (!is.na(r$cutoff)) plot = plot + geom_vline(xintercept = (r$cutoff - 0.5)/total, linetype = "dotted", linewidth = 1)
        plot
    }, height = plot_height("distPlot", 0.62))

    # Power at every number of tasters, for the chosen skill
    curve <- reactive(data.frame(n = 1:60, power = sapply(1:60, function(n) power_calc(n, input$skill/100)$power)))

    output$curvePlot <- renderPlot({
        # Power can dip as tasters are added, so ask for the size from which it stays above 80%
        below = which(curve()$power < 0.8)
        needed = if (length(below) == 0) 1 else max(below) + 1

        ggplot(curve(), aes(n, power)) +
            geom_hline(yintercept = 0.8, linetype = "dashed", color = "grey40") +
            geom_line(linewidth = 1.2) +
            geom_point(data = data.frame(n = input$n, power = results()$power), color = red, size = 5) +
            scale_y_continuous(limits = c(0, 1), breaks = seq(0, 1, 0.2), labels = percent_axis) +
            labs(title = "Power by Number of Tasters",
                 subtitle = if (input$skill == 0) "Nobody can tell, so any rejection is a false positive"
                            else if (needed > 60) "80% power needs more than 60 tasters"
                            else paste0("80% power needs ", needed, if (needed == 1) " taster" else " tasters"),
                 x = "Number of tasters", y = "Chance of a significant result") + plotTheme
    }, height = plot_height("curvePlot", 0.62))
}

# Run the application
shinyApp(ui = ui, server = server)
