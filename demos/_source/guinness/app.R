#
# This is a Shiny web application. You can run the application by clicking
# the 'Run App' button above.
#
# Find out more about building applications with Shiny here:
#
#    http://shiny.rstudio.com/
#
options(scipen=999)

library(shiny)
library(ggplot2)
library(shinythemes)
library(markdown)

mu = 133
stdev = mean(c(sqrt(2)*(0.5/qnorm(0.1, lower.tail=FALSE)),
               sqrt(5)*(0.5/qnorm(0.025, lower.tail=FALSE))))
nSims = 100000

# Draw nSims samples of size n. Each column is one sample.
draw_samples = function(n) matrix(rnorm(n*nSims, mu, stdev), n)

# Share of values in each bin. Values beyond the ends are not drawn, but still count in the total.
bin_shares = function(x, from, to, width){
    breaks = seq(from, to, by = width)
    counts = tabulate(findInterval(x, breaks), nbins = length(breaks))[-length(breaks)]
    data.frame(mid = head(breaks, -1) + width/2, share = counts/length(x))
}

percent = function(x) paste0(formatC(x*100, format = "f", digits = 1), "%")

plotTheme = theme_bw() +
    theme(axis.text = element_text(size=12, color="black"),
          plot.title = element_text(color="black", size=16, face="bold"),
          plot.subtitle = element_text(size=13),
          axis.title = element_text(color="black", size=13, face="bold"))

# Define UI
ui <- fluidPage(

    theme = shinytheme("paper"),

    # Keep the page from stretching on wide screens
    style = "max-width: 1200px;",

    # Application title
    titlePanel("Statistics at Guinness"),
    tabsetPanel(

        tabPanel("Gosset's Dilemma", br(),
                 fluidRow(
                     column(6, withMathJax(includeMarkdown("population_text.Rmd"))),
                     column(6, withMathJax(includeMarkdown("sample_text.Rmd")))
                 ),
                 fluidRow(
                     column(6, sliderInput("n", "Sample size (n):", min = 2, max = 10, value = 2, step = 1, width = "100%")),
                     column(6, h4(htmlOutput("meansText")))
                 ),
                 fluidRow(
                     column(6, plotOutput("popDist", height = "auto")),
                     column(6, plotOutput("meansPlot", height = "auto"))
                 ),
                 fluidRow(column(12, tableOutput("sampleTable")))
        ),

        tabPanel("The t-Distribution", br(),
                 withMathJax(includeMarkdown("t_text.Rmd")),
                 fluidRow(
                     column(4, sliderInput("nT", "Sample size (n):", min = 2, max = 30, value = 5, step = 1, width = "100%"),
                            htmlOutput("tText")),
                     column(8, plotOutput("tPlot", height = "auto"))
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

    # ---- Gosset's Dilemma ----

    output$popDist <- renderPlot({
        ggplot(data = data.frame(x = c(131, 135)), aes(x)) +
            stat_function(fun = dnorm, n = 201, args = list(mean = mu, sd = stdev), linewidth=1.5) +
            geom_vline(xintercept = mu, color="blue", linetype="dashed", linewidth=1) +
            labs(title = "Population of Barrels",
                 subtitle = paste0("\u03BC = ", mu, ", \u03C3 = ", round(stdev, 2)),
                 x = "Degrees Saccharine", y = "Frequency") + plotTheme
    }, height = plot_height("popDist", 0.55))

    samples <- reactive(draw_samples(input$n))
    sampleMeans <- reactive(colMeans(samples()))

    output$meansText <- renderText({
        within = mean(abs(sampleMeans() - mu) <= 0.5)
        paste0("<b>", percent(within), "</b> of the sample means are within 0.5 of the population mean of 133.")
    })

    output$meansPlot <- renderPlot({
        bins = bin_shares(sampleMeans(), 131, 135, 0.1)
        bins$within = abs(bins$mid - mu) < 0.5

        ggplot(bins, aes(mid, share, fill = within)) + geom_col(width = 0.1, color = "white") +
            geom_vline(xintercept = c(mu - 0.5, mu + 0.5), linetype = "dotted") +
            scale_fill_manual(values = c("TRUE" = "#2a78d6", "FALSE" = "grey60"), guide = "none") +
            scale_y_continuous(labels = function(b) paste0(b*100, "%")) +
            labs(title = paste0("Means of 100,000 Samples of ", input$n, " Barrels"),
                 subtitle = "Blue: within 0.5 of the population mean",
                 x = "Mean Degrees Saccharine", y = "Share of samples") + plotTheme
    }, height = plot_height("meansPlot", 0.55))

    output$sampleTable <- renderTable({
        first = samples()[, 1:3]
        means = colMeans(first)
        data.frame(Sample = 1:3,
                   Observations = apply(first, 2, function(x) paste(formatC(x, format = "f", digits = 2), collapse = ", ")),
                   Mean = formatC(means, format = "f", digits = 2),
                   Error = formatC(abs(means - mu), format = "f", digits = 2))
    }, caption = "The first three samples", caption.placement = "top")

    # ---- The t-Distribution ----

    # Distance of each sample mean from the population mean, in standard errors estimated from the sample itself
    tStats <- reactive({
        n = input$nT
        x = draw_samples(n)
        means = colMeans(x)
        s = sqrt(colSums((x - rep(means, each = n))^2)/(n - 1))
        (means - mu)/(s/sqrt(n))
    })

    output$tText <- renderText({
        n = input$nT
        cutoff = qt(0.975, n - 1)
        paste0("<p>Share of samples whose interval contains the population mean:</p>",
               "<p>Normal curve (\u00B11.96): <b>", percent(mean(abs(tStats()) <= qnorm(0.975))), "</b><br>",
               "t-distribution (\u00B1", formatC(cutoff, format = "f", digits = 2), "): <b>",
               percent(mean(abs(tStats()) <= cutoff)), "</b></p>")
    })

    output$tPlot <- renderPlot({
        bins = bin_shares(tStats(), -6, 6, 0.2)
        x = seq(-6, 6, length.out = 601)
        curves = rbind(data.frame(x, y = dnorm(x), curve = "Normal"),
                       data.frame(x, y = dt(x, input$nT - 1), curve = "t-distribution"))

        ggplot(bins, aes(mid, share/0.2)) + geom_col(width = 0.2, fill = "grey80", color = "white") +
            geom_line(data = curves, aes(x, y, color = curve, linetype = curve), linewidth = 1.3) +
            scale_color_manual(name = NULL, values = c("Normal" = "red", "t-distribution" = "blue")) +
            scale_linetype_manual(name = NULL, values = c("Normal" = "dashed", "t-distribution" = "solid")) +
            coord_cartesian(xlim = c(-6, 6), ylim = c(0, 0.42)) +
            labs(title = paste0("t for 100,000 Samples of ", input$nT, " Barrels"),
                 x = "t", y = "Density") + plotTheme +
            theme(legend.position = "bottom", legend.text = element_text(size = 14), legend.key.width = unit(0.5, "in"))
    }, height = plot_height("tPlot", 0.5))

}

# Run the application
shinyApp(ui = ui, server = server)
