#
# This is a Shiny web application. You can run the application by clicking
# the 'Run App' button above.
#
# Find out more about building applications with Shiny here:
#
#    http://shiny.rstudio.com/
#

library(shiny)
library(ggplot2)
library(knitr)
library(markdown)

pControl = 0.5

# Load and render text
rmdfiles <- "power_text.Rmd"
sapply(rmdfiles, knit, quiet = T)

# Define UI
ui <- fluidPage(

    # Keep the page from stretching on wide screens
    style = "max-width: 1200px;",

    # Application title
    titlePanel("Power Calculation"),

    # First row: sliders on the left and text on the right
    fluidRow(
        column(3,
            sliderInput("p",
                        "Click Rate (Treatment):",
                        min = 0.1,
                        max = 0.9,
                        value = 0.6),
            sliderInput("n",
                        "Sample Size (in Each Experimental Group):",
                        min = 5,
                        max = 1000,
                        value = 30)
        ),
        column(9,
            withMathJax(includeMarkdown("power_text.Rmd")),
            uiOutput("sampleSize")
        )
    ),

    # Second row: the two distributions, and power by sample size
    fluidRow(
        column(6, plotOutput("distPlot", height = "auto")),
        column(6, plotOutput("curvePlot", height = "auto"))
    )
)

# Two-sided test of the difference in click rates (treatment - control), using the normal approximation.
# The printed power and the plot both come from these values, so the red area equals the printed power.
power_calc <- function(pTreatment, n, alpha = 0.05) {
    diff = pTreatment - pControl
    se = sqrt((pTreatment*(1-pTreatment) + pControl*(1-pControl)) / n)
    crit = qnorm(1 - alpha/2) * se
    power = pnorm(-crit, diff, se) + pnorm(crit, diff, se, lower.tail = FALSE)
    list(diff = diff, se = se, crit = crit, power = power)
}

# Smallest sample size (in each group) that reaches the target power. NA if there is no true difference.
n_needed <- function(pTreatment, target = 0.8) {
    if (abs(pTreatment - pControl) < 1e-9) return(NA)
    ceiling(uniroot(function(n) power_calc(pTreatment, n)$power - target, c(1, 1e6), tol = 1e-6)$root)
}

server <- function(input, output, session) {

    # Set each plot's height from its width, so that its proportions never change
    plot_height <- function(id, ratio) function() {
        width = session$clientData[[paste0("output_", id, "_width")]]
        if (is.null(width) || width == 0) 300 else width * ratio
    }

    results <- reactive(power_calc(input$p, input$n))

    output$sampleSize <- renderUI({
        withMathJax(
            helpText(paste0("$$Power = 1 - \\beta = ", round(results()$power * 100), "\\%$$"))
        )
    })

    output$distPlot <- renderPlot({
        r = results()

        # Include the cutoffs in the grid so the shaded regions meet exactly there
        x = sort(c(seq(-1.2, 1.2, length.out = 2001), -r$crit, r$crit))
        effect = data.frame(x, y = dnorm(x, r$diff, r$se))
        noEffect = data.frame(x, y = dnorm(x, 0, r$se))

        ggplot(effect, aes(x, y)) + theme_bw() +
            geom_area(data = subset(effect, x <= -r$crit), alpha = 0.5, fill = "red") +
            geom_area(data = subset(effect, x >= r$crit), alpha = 0.5, fill = "red") +
            geom_area(data = subset(effect, abs(x) <= r$crit), alpha = 0.5, fill = "blue") +
            geom_line(data = noEffect, aes(linetype = "solid"), linewidth = 1.5) +
            geom_line(aes(linetype = "dashed"), linewidth = 1.5) +
            geom_vline(xintercept = c(-r$crit, r$crit), linetype = "dotted") +
            labs(title = "What an Experiment Might Observe",
                 subtitle = paste0("Red area (power): ", round(r$power * 100), "%")) +
            scale_x_continuous(name = "Observed difference in click rates (treatment - control)",
                               breaks = seq(-1, 1, 0.5),
                               labels = function(b) paste0(b * 100, " pts")) +
            scale_linetype_identity(name = "",
                                    breaks = c("dashed", "solid"),
                                    labels = c("True difference", "No difference"),
                                    guide = "legend") +
            theme(axis.text.x = element_text(face = "bold", size = 14),
                  axis.text.y = element_blank(),
                  axis.title.x = element_text(size = 14),
                  axis.title.y = element_blank(),
                  legend.position = "bottom",
                  plot.title = element_text(size = 18, face = "bold"), plot.subtitle = element_text(size = 14),
                  legend.text = element_text(size = 14), legend.key.width = unit(0.6, "in"))
    }, height = plot_height("distPlot", 0.62))

    # Power at every sample size, for the chosen click rate
    output$curvePlot <- renderPlot({
        needed = n_needed(input$p)
        curve = data.frame(n = 5:1000)
        curve$power = power_calc(input$p, curve$n)$power

        subtitle = if (is.na(needed)) {
            "No true difference: power stays at the 5% false positive rate"
        } else {
            paste0("80% power needs ", format(needed, big.mark = ","), " people in each group",
                   if (needed > 1000) " (off the chart)" else "")
        }

        plot = ggplot(curve, aes(n, power)) + theme_bw() +
            geom_hline(yintercept = 0.8, linetype = "dashed", color = "grey40") +
            geom_line(linewidth = 1.5) +
            geom_point(data = data.frame(n = input$n, power = results()$power), color = "red", size = 6) +
            scale_y_continuous(limits = c(0, 1), breaks = seq(0, 1, 0.2),
                               labels = function(b) paste0(b * 100, "%")) +
            labs(title = "Power by Sample Size", subtitle = subtitle,
                 x = "Sample size in each group", y = "Power") +
            theme(axis.text = element_text(face = "bold", size = 14),
                  axis.title = element_text(size = 14),
                  plot.title = element_text(size = 18, face = "bold"), plot.subtitle = element_text(size = 14))

        if (!is.na(needed) && needed >= 5 && needed <= 1000) {
            plot = plot + geom_segment(x = needed, xend = needed, y = 0, yend = 0.8, linetype = "dashed", color = "grey40")
        }
        plot
    }, height = plot_height("curvePlot", 0.62))
}

# Run the application 
shinyApp(ui = ui, server = server)
