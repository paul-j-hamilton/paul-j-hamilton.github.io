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
library(markdown)

# mltools was only used for mse(); defined here so the app needs one less package
mse = function(preds, actuals) mean((actuals - preds)^2)
library(shinythemes)
library(knitr)

# Define data generating function
data_gen = function(x){
    return(cos(x*pi*1.5))
}


# This seed was chosen, out of 120,000 tried, because its test MSE falls and then rises smoothly.
# Most samples of this size give a more jagged curve.
set.seed(94051)
n = 50
noise = 0.25

maxDegree = 20

# Generate training data
Xtrain = runif(n, -1, 1)
Ytrain = data_gen(Xtrain) + rnorm(n) * noise
train = data.frame(X = Xtrain, Y = Ytrain)

# Generate test data
Xtest = runif(n, -1, 1)
Ytest = data_gen(Xtest) + rnorm(n) * noise
test = data.frame(X = Xtest, Y = Ytest)

fit_model = function(degree) lm(Y~poly(X, degree), data = train)

# Training and test MSE for every degree
errors = do.call(rbind, lapply(1:maxDegree, function(degree){
    model = fit_model(degree)
    data.frame(degree = degree,
               set = c("Training Set", "Test Set"),
               mse = c(mse(predict(model, newdata = train), train$Y),
                       mse(predict(model, newdata = test), test$Y)))
}))

# Load and render text
rmdfiles <- "overfitting_text.Rmd"
sapply(rmdfiles, knit, quiet = T)

# Define layout of the app
ui <- fluidPage(
    theme = shinytheme("cosmo"),

    # Keep the page from stretching on wide screens
    style = "max-width: 1200px;",

    # Application title
    titlePanel("Overfitting"),

    # First row: slider on the left and text on the right
    fluidRow(
        column(3,
            sliderInput("p",
                        "Highest Degree Polynomial:",
                        min = 1,
                        max = maxDegree,
                        value = 1,
                        step = 1)
        ),
        column(9, withMathJax(includeMarkdown("overfitting_text.Rmd")))
    ),
    
    # Second row: three plots
    fluidRow(
        column(4,plotOutput("trainPlot", height = "auto")),
        column(4,plotOutput("funcPlot", height = "auto")),
        column(4,plotOutput("testPlot", height = "auto"))
    ),

    # Third row: training and test MSE by degree
    fluidRow(
        column(8, offset = 2, plotOutput("msePlot", height = "auto"))
    )
)

# Points at which to draw the curves, covering the full range of the data
xGrid = seq(-1, 1, length.out = 500)

plotTheme = theme(plot.title = element_text(size = 20, face = "bold"), plot.subtitle = element_text(size = 15),
                  axis.title = element_text(size = 20, face = "bold"))

# Define each object in the app
server <- function(input, output, session) {

    # Set each plot's height from its width, so that its proportions never change
    plot_height <- function(id, ratio) function() {
        width = session$clientData[[paste0("output_", id, "_width")]]
        if (is.null(width) || width == 0) 300 else width * ratio
    }

    # The one model used for every curve, fit on all of the training data
    model <- reactive(fit_model(input$p))

    fitted_curve <- reactive({
        data.frame(X = xGrid, Y = predict(model(), newdata = data.frame(X = xGrid)))
    })

    # Plot a data set with the fitted curve. coord_cartesian() zooms without dropping data.
    plot_fit <- function(points, title) {
        fitMSE = round(mse(predict(model(), newdata = points), points$Y), 4)

        ggplot(points, aes(X, Y)) + geom_point(size=2) +
            geom_line(data = fitted_curve(), color = "blue", linewidth = 1) +
            coord_cartesian(xlim = c(-1, 1), ylim = c(-2, 2)) +
            labs(title = title, subtitle = paste0(title, " MSE: ", fitMSE)) +
            plotTheme
    }

    output$trainPlot <- renderPlot(plot_fit(train, "Training Set"), height = plot_height("trainPlot", 0.8))

    output$testPlot <- renderPlot(plot_fit(test, "Test Set"), height = plot_height("testPlot", 0.8))

    # Compare the fitted curve with the data generating function
    output$funcPlot <- renderPlot({
        colors = c("True Function" = "red", "Model Fit" = "blue")

        ggplot(fitted_curve(), aes(X, Y)) +
            geom_line(aes(color = "Model Fit"), linewidth = 1) +
            geom_line(data = data.frame(X = xGrid, Y = data_gen(xGrid)), aes(color = "True Function"), linewidth = 1) +
            coord_cartesian(xlim = c(-1, 1), ylim = c(-2, 2)) +
            labs(title = "True Function", color = NULL) +
            scale_color_manual(values = colors) +
            plotTheme + theme(legend.text = element_text(size = 15), legend.position = "top",
                              legend.justification = "left", legend.margin = margin(0, 0, 0, 0),
                              legend.box.spacing = unit(4, "pt"))
    }, height = plot_height("funcPlot", 0.8))

    # Training and test MSE by degree
    output$msePlot <- renderPlot({
        current = subset(errors, degree == input$p)

        ggplot(errors, aes(degree, mse, color = set, shape = set)) +
            geom_vline(xintercept = input$p, linetype = "dashed", color = "grey50") +
            geom_line(linewidth = 1) + geom_point(size = 3) +
            geom_point(data = current, size = 6) +
            scale_x_continuous(breaks = 1:maxDegree, minor_breaks = NULL) +
            coord_cartesian(xlim = c(1, maxDegree), ylim = c(0, max(errors$mse))) +
            scale_color_manual(values = c("Training Set" = "#1b7f5c", "Test Set" = "#d95f02")) +
            labs(title = "MSE by Degree",
                 subtitle = "Dashed line: the degree you chose",
                 x = "Highest Degree Polynomial", y = "MSE", color = NULL, shape = NULL) +
            plotTheme + theme(axis.text = element_text(size = 13),
                              legend.text = element_text(size = 15), legend.position = "bottom")
    }, height = plot_height("msePlot", 0.36))

}

# Run the application 
shinyApp(ui = ui, server = server)
